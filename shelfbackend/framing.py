"""Framing of the pickled messages between the backend and its clients.

TCP is a byte stream: one recv() may return part of a message, or several messages. Each
message is therefore sent as a 4 byte big endian length followed by that many bytes of
pickled message, and the receiver keeps the bytes of a message that has not fully arrived.
"""

import pickle
import struct
from typing import Any

_HEADER = struct.Struct("!I")
# Larger messages are taken as a protocol error, eg. a client still sending unframed pickles
MAX_MESSAGE_SIZE = 16 * 1024 * 1024


class FramingError(Exception):
    """The received data is not a framed message"""


def encode(message: Any) -> bytes:
    """The bytes to send for message"""
    data = pickle.dumps(message)
    return _HEADER.pack(len(data)) + data


class MessageReader:
    """Collects received bytes and returns the messages in them as they are completed"""

    def __init__(self):
        self._buffer = bytearray()

    def feed(self, data: bytes):
        self._buffer += data

    def has_message(self) -> bool:
        """If a complete message has been received"""
        if len(self._buffer) < _HEADER.size:
            return False
        (length,) = _HEADER.unpack_from(self._buffer)
        return len(self._buffer) >= _HEADER.size + length

    def next_message(self) -> Any|None:
        """The next complete message, None if it has not fully arrived yet.
        Raises FramingError if the data is not framed messages."""
        if len(self._buffer) < _HEADER.size:
            return None
        (length,) = _HEADER.unpack_from(self._buffer)
        if length > MAX_MESSAGE_SIZE:
            raise FramingError(f"Message of {length} bytes, not a framed message?")
        if len(self._buffer) < _HEADER.size + length:
            return None
        data = bytes(self._buffer[_HEADER.size:_HEADER.size + length])
        del self._buffer[:_HEADER.size + length]
        try:
            return pickle.loads(data)
        except Exception as e:
            raise FramingError(f"Cannot unpickle message: {e}") from e

    def messages(self) -> list[Any]:
        """All complete messages received so far"""
        result: list[Any] = []
        while (message := self.next_message()) is not None:
            result.append(message)
        return result

    def clear(self):
        self._buffer.clear()
