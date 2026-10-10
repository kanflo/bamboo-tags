"""The dialog for editing a filament in the filament database"""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any

from remi import gui
from remi.gui import *

from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from client import ShelfClient


logger = logging.getLogger(__name__)

FILAMENTS_PATH = Path(__file__).parent.parent.resolve() / "pybambu" / "filaments.json"


def read_filament_types() -> dict[str, str]:
    """Read the type code -> filament description mapping"""
    with open(FILAMENTS_PATH, "r") as f:
        return json.load(f)


def lookup_spool_weight(spool_weights: list[dict[str, Any]], maker: str, type_code: str) -> int|None:
    """Look up the empty spool weight for maker and type in a GetSpoolWeightsResponse list,
    falling back to the maker default."""
    for tc in [type_code, ""]:
        for sw in spool_weights:
            if str(sw.get("maker", "")).strip().lower() == maker.strip().lower() and sw.get("type_code", "") == tc:
                return int(sw["empty_weight"])
    return None


class FilamentEditDialog(SimpleSettings):
    """A dialog for editing a filament in the filament database.
    The parent is notified via settings_ok() and can fetch the edited filament using get_filament().
    The weight can always be edited, the other fields only when the filament's tag is present in the shelf.
    The Delete button calls user_action("filament_delete") of the parent.

    The remaining filament can be entered directly or computed from a measured spool weight and the
    empty spool weight. The empty spool weight defaults to the value known for the maker and filament type.
    Weighing a new spool or an empty spool teaches the empty spool weight, see spool_weight_to_save()."""

    STATE_IN_USE = "In use"
    STATE_NEW = "New, full spool"
    STATE_EMPTY = "Empty"
    DEFAULT_NOMINAL_WEIGHT = 1000

    # Fields that can only be edited when the tag is present
    TAG_FIELDS = ["maker", "type", "color_name", "color_code", "owner"]
    # The filament keys of the fields above
    TAG_KEYS = ["maker", "type_code", "color_name", "color_code", "owner"]

    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent, filament: dict[str, Any], tag_present: bool, spool_weights: list[dict[str, Any]]|None = None):
        """
        Args:
            client (ShelfClient): The backend client.
            parent (SimpleSettingsParent): The parent, will receive settings_ok/settings_closed.
            filament (dict[str, Any]): The filament to edit, as received in GetFilamentsResponse.
            tag_present (bool): If the filament's tag is present in the shelf.
            spool_weights (list[dict[str, Any]]): Known empty spool weights, as received in GetSpoolWeightsResponse.
        """
        self._filament: dict[str, Any] = dict(filament)
        self._tag_present = tag_present
        self._spool_weights: list[dict[str, Any]] = spool_weights if spool_weights is not None else []
        SimpleSettings.__init__(self, client=client, parent=parent, dialog_key="filament_edit", title="Edit filament", button_mode=ButtonMode.CANCEL_OK, width="500px") # pyright: ignore[reportUnknownMemberType]

        self._filament_types = read_filament_types()
        type_code: str = str(filament.get("type_code", ""))
        type_names: list[str] = sorted(self._filament_types.values())
        if type_code in self._filament_types:
            selected_name = self._filament_types[type_code]
        else:
            # In case our filament list is out of sync with the database
            selected_name = f"Unknown ({type_code})"
            type_names.insert(0, selected_name)

        self.add_label_setting("UID", "uid", str(filament.get("uid", "")))
        self.add_string_setting("Maker", "maker", str(filament.get("maker", "")))
        self.add_dropdown_setting("Filament type", "type", type_names, type_names.index(selected_name))
        self.add_string_setting("Color name", "color_name", str(filament.get("color_name", "")))

        # Remi's color picker only supports #RRGGBB, the database stores RRGGBBAA
        color_code: str = str(filament.get("color_code", ""))
        if len(color_code) < 6:
            color_code = "000000"
        self._initial_color = f"#{color_code[:6]}".lower()
        self.color_picker = gui.ColorPicker(self._initial_color, width=200, height=20)
        self.add_input("color_code", self.color_picker)
        self._add_row("Color", "color_code", self.color_picker)

        self.add_string_setting("Owner", "owner", str(filament.get("owner", "")))
        self.add_label_setting("Owner serial", "owner_serial", str(filament.get("owner_serial", "")))

        self.add_header("Weight")
        self.add_dropdown_setting("Spool", "spool_state", [self.STATE_IN_USE, self.STATE_NEW, self.STATE_EMPTY], 0)
        self.add_string_setting("Measured weight (g)", "measured", "")
        # The empty spool weight is "automatic" until the user types in it, then it no longer
        # follows the maker and filament type
        empty_spool_weight = filament.get("empty_spool_weight")
        self._empty_auto: bool = empty_spool_weight is None
        if empty_spool_weight is None:
            empty_spool_weight = self.lookup_empty_spool_weight(str(filament.get("maker", "")), str(filament.get("type_code", "")))
        self.add_string_setting("Empty spool (g)", "empty_spool_weight", "" if empty_spool_weight is None else str(empty_spool_weight))
        self.add_string_setting("Nominal net weight (g)", "nominal", str(self.DEFAULT_NOMINAL_WEIGHT))
        weight = filament.get("weight", 0)
        self.add_string_setting("Remaining (g)", "weight", "" if weight in (None, 0, "0") else str(weight))
        self.add_label_setting("", "weight_info", "")

        for key in ["measured", "empty_spool_weight", "nominal", "weight"]:
            self._inputs[key].onkeyup.do(self._on_weight_key) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        self._inputs["spool_state"].onchange.do(self._on_spool_changed) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        self._inputs["maker"].onchange.do(self._on_spool_changed) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        self._inputs["type"].onchange.do(self._on_spool_changed) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        self._update_weights()

        self.add_bottom_left_button("Delete", "filament_delete")

        if not tag_present:
            for key in self.TAG_FIELDS:
                self._inputs[key].set_enabled(False) # pyright: ignore[reportUnknownMemberType]
            self.stop_spinner("Place the spool in the shelf to edit more than the weight")

    def _add_row(self, title: str, key: str, widget: gui.Widget):
        """Add a labeled row with an arbitrary widget, styled like the SimpleSettings rows"""
        label = Label(title)
        label.css_margin = "0px 5px"
        label.style["min-width"] = "30%"
        container = HBox()
        container.style.update({"justify-content": "space-between", "overflow": "auto", "padding": "3px"}) # pyright: ignore[reportUnknownMemberType]
        container.append(label, key="lbl" + key) # pyright: ignore[reportUnknownMemberType]
        container.append(widget, key=key) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key=key) # pyright: ignore[reportUnknownMemberType]

    def lookup_empty_spool_weight(self, maker: str, type_code: str) -> int|None:
        """Look up the empty spool weight for maker and type, falling back to the maker default."""
        return lookup_spool_weight(self._spool_weights, maker, type_code)

    def _selected_type_code(self) -> str:
        type_name = str(self.get_input_value("type"))
        for code, name in self._filament_types.items():
            if name == type_name:
                return code
        return str(self._filament.get("type_code", ""))

    def _int_field(self, key: str, name: str) -> int|None:
        """Parse an optional non-negative integer field, raises ValueError with a message for the user"""
        value = str(self.get_input_value(key)).strip()
        if len(value) == 0:
            return None
        try:
            result = int(value)
        except ValueError:
            raise ValueError(f"{name} must be an integer")
        if result < 0:
            raise ValueError(f"{name} cannot be negative")
        return result

    def _compute_weights(self) -> tuple[int|None, int|None, bool]:
        """Compute remaining filament and empty spool weight from the weight fields.
        Returns (remaining, empty spool weight, measured). Raises ValueError with a message for the user."""
        measured = self._int_field("measured", "Measured weight")
        empty = self._int_field("empty_spool_weight", "Empty spool weight")
        nominal = self._int_field("nominal", "Nominal net weight")
        remaining = self._int_field("weight", "Remaining")
        state = str(self.get_input_value("spool_state"))
        if measured is None:
            if state != self.STATE_IN_USE:
                raise ValueError("Enter the measured weight")
            return remaining, empty, False
        if state == self.STATE_EMPTY:
            return 0, measured, True
        if state == self.STATE_NEW:
            if nominal is None:
                raise ValueError("Enter the nominal net weight")
            if measured < nominal:
                raise ValueError("Measured weight is less than the nominal net weight")
            return nominal, measured - nominal, True
        if empty is None:
            raise ValueError("Enter the empty spool weight, or weigh the spool when new or empty")
        if measured < empty:
            raise ValueError("Measured weight is less than the empty spool weight")
        return measured - empty, empty, True

    def _set_field(self, key: str, value: str):
        widget = self._inputs[key]
        if widget.get_text() != value: # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
            widget.set_text(value) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]

    def _set_field_enabled(self, key: str, enabled: bool):
        widget = self._inputs[key]
        if ("disabled" not in widget.attributes) != enabled: # pyright: ignore[reportUnknownMemberType]
            widget.set_enabled(enabled) # pyright: ignore[reportUnknownMemberType]

    def _update_weights(self):
        """Update the computed weight fields and the info line from the current input"""
        state = str(self.get_input_value("spool_state"))
        has_measured = len(str(self.get_input_value("measured")).strip()) > 0
        self._set_field_enabled("nominal", state == self.STATE_NEW)
        self._set_field_enabled("empty_spool_weight", state == self.STATE_IN_USE or not has_measured)
        self._set_field_enabled("weight", state == self.STATE_IN_USE and not has_measured)
        try:
            remaining, empty, measured = self._compute_weights()
        except ValueError as e:
            self._set_field("weight_info", str(e))
            return
        if measured:
            self._set_field("weight", "" if remaining is None else str(remaining))
            if state != self.STATE_IN_USE:
                self._set_field("empty_spool_weight", "" if empty is None else str(empty))
        if state == self.STATE_EMPTY:
            info = "The measured weight will be saved as the empty spool weight"
        elif state == self.STATE_NEW:
            info = "The empty spool weight is measured minus nominal weight"
        elif measured:
            info = f"{remaining} g of filament left"
        elif self._empty_auto and empty is not None:
            info = "Empty spool weight from what is known about this maker"
        else:
            info = ""
        self._set_field("weight_info", info)

    def _on_weight_key(self, widget: gui.TextInput, new_value: str, keycode: int):
        """A key was released in one of the weight fields"""
        del keycode
        # onkeyup does not update the server side value, do that without sending it back to the browser
        widget.disable_update() # pyright: ignore[reportUnknownMemberType]
        widget.set_value(new_value) # pyright: ignore[reportUnknownMemberType]
        widget.enable_update() # pyright: ignore[reportUnknownMemberType]
        if widget is self._inputs["empty_spool_weight"]:
            self._empty_auto = False
        self._update_weights()

    def _on_spool_changed(self, widget: gui.Widget, new_value: str):
        """Spool state, maker or filament type changed"""
        del widget, new_value
        if self._empty_auto:
            empty = self.lookup_empty_spool_weight(str(self.get_input_value("maker")), self._selected_type_code())
            self._set_field("empty_spool_weight", "" if empty is None else str(empty))
        self._update_weights()

    def validate(self) -> str|None:
        """Validate input fields, returns an error message or None if all is fine"""
        try:
            self._compute_weights()
        except ValueError as e:
            return str(e)
        if self._tag_present:
            for key in ["maker", "color_name", "owner"]:
                if "/" in str(self.get_input_value(key)):
                    return "'/' is not allowed"
        return None

    @property
    def tag_present(self) -> bool:
        return self._tag_present

    def tag_modified(self) -> bool:
        """Returns True if any field stored on the tag was modified"""
        f = self.get_filament()
        return any(str(f.get(k, "")) != str(self._filament.get(k, "")) for k in self.TAG_KEYS)

    def get_filament(self) -> dict[str, Any]:
        """Return the filament with the values from the dialog applied"""
        f = dict(self._filament)
        remaining, empty, measured = self._compute_weights()
        f["weight"] = remaining if remaining is not None else 0
        f["empty_spool_weight"] = empty
        if measured:
            f["weighed_at"] = datetime.now().astimezone(timezone.utc)
        if not self._tag_present:
            return f

        f["maker"] = str(self.get_input_value("maker")).strip()
        f["color_name"] = str(self.get_input_value("color_name")).strip()
        f["owner"] = str(self.get_input_value("owner")).strip()

        color = str(self.color_picker.get_value()).lower() # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        if color != self._initial_color:
            # Keep the alpha channel of the original color code, or make it opaque
            old_color_code = str(self._filament.get("color_code", ""))
            alpha = old_color_code[6:8] if len(old_color_code) == 8 else "ff"
            f["color_code"] = color.replace("#", "") + alpha

        type_name = str(self.get_input_value("type"))
        for code, name in self._filament_types.items():
            if name == type_name:
                f["type_code"] = code
                f["filament_description"] = name
                break
        # else: "Unknown (...)" was kept, leave type_code untouched
        return f

    def spool_weight_to_save(self) -> tuple[str, str, int, bool]|None:
        """The empty spool weight learned in this dialog, as (maker, type_code, empty weight, overwrite),
        or None if nothing should be saved. A weighed empty spool is exact and overwrites the known value,
        a weight derived from a new spool or entered by hand is only saved if nothing is known."""
        f = self.get_filament()
        empty = f.get("empty_spool_weight")
        if empty is None:
            return None
        maker = str(f.get("maker", "")).strip()
        type_code = str(f.get("type_code", ""))
        if len(maker) == 0:
            return None
        state = str(self.get_input_value("spool_state"))
        has_measured = len(str(self.get_input_value("measured")).strip()) > 0
        if state == self.STATE_EMPTY and has_measured:
            return (maker, type_code, int(empty), True)
        if state == self.STATE_NEW and has_measured:
            return (maker, type_code, int(empty), False)
        if not self._empty_auto and self.lookup_empty_spool_weight(maker, type_code) is None:
            return (maker, type_code, int(empty), False)
        return None

    @property
    def filament(self) -> dict[str, Any]:
        """The filament as it was when the dialog was opened"""
        return self._filament

    def show_error(self, message: str):
        """Show an error message at the bottom of the dialog"""
        self.stop_spinner(message)
