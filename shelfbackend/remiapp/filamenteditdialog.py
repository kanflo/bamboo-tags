"""The dialog for editing a filament in the filament database"""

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


class FilamentEditDialog(SimpleSettings):
    """A dialog for editing a filament in the filament database.
    The parent is notified via settings_ok() and can fetch the edited filament using get_filament().
    The weight can always be edited, the other fields only when the filament's tag is present in the shelf.
    The Delete button calls user_action("filament_delete") of the parent."""

    # Fields that can only be edited when the tag is present
    TAG_FIELDS = ["maker", "type", "color_name", "color_code", "owner"]
    # The filament keys of the fields above
    TAG_KEYS = ["maker", "type_code", "color_name", "color_code", "owner"]

    def __init__(self, client: ShelfClient, parent: SimpleSettingsParent, filament: dict[str, Any], tag_present: bool):
        """
        Args:
            client (ShelfClient): The backend client.
            parent (SimpleSettingsParent): The parent, will receive settings_ok/settings_closed.
            filament (dict[str, Any]): The filament to edit, as received in GetFilamentsResponse.
            tag_present (bool): If the filament's tag is present in the shelf.
        """
        self._filament: dict[str, Any] = dict(filament)
        self._tag_present = tag_present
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

        weight = filament.get("weight", 0)
        self.add_string_setting("Weight (g)", "weight", "" if weight in (None, 0, "0") else str(weight))
        self.add_string_setting("Owner", "owner", str(filament.get("owner", "")))
        self.add_label_setting("Owner serial", "owner_serial", str(filament.get("owner_serial", "")))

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

    def validate(self) -> str|None:
        """Validate input fields, returns an error message or None if all is fine"""
        weight = str(self.get_input_value("weight")).strip()
        if len(weight) > 0:
            try:
                if int(weight) < 0:
                    return "Weight cannot be negative"
            except ValueError:
                return "Weight must be an integer"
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
        weight = str(self.get_input_value("weight")).strip()
        f["weight"] = int(weight) if len(weight) > 0 else 0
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

    @property
    def filament(self) -> dict[str, Any]:
        """The filament as it was when the dialog was opened"""
        return self._filament

    def show_error(self, message: str):
        """Show an error message at the bottom of the dialog"""
        self.stop_spinner(message)
