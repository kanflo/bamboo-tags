"""Compatibility shims for running on Python 3.10. Import this before pybambu."""

import enum

if not hasattr(enum, "StrEnum"):
    # StrEnum was added in Python 3.11 and pybambu imports it from enum
    class StrEnum(str, enum.Enum):
        def __str__(self) -> str:
            return str(self.value)

    enum.StrEnum = StrEnum # pyright: ignore[reportAttributeAccessIssue]
