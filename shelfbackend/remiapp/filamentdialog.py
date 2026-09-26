"""The dialog for viewing filaments"""

import logging
from operator import le
from pathlib import Path
from typing import Any

from flask import json
from remi import gui
from remi.gui import *
from remi import App

from remiapp import widgets
from remiapp.simplesettings import SimpleSettings, ButtonMode, SimpleSettingsParent
from datatypes.tag import Tag
from client import ShelfClient
import messages


logger = logging.getLogger(__name__)

DIALOG_WIDTH = 800

class FilamentsDialog(SimpleSettings, SimpleSettingsParent):
    """A dialog for viewing filaments"""

    def __init__(self, app: App, client: ShelfClient, parent: SimpleSettingsParent, filaments: list[dict[str, str]]):
        """
        Args:
            client (ShelfClient): The backend client.
            parent (SimpleSettingsParent): The parent widget.
            filaments (list[dict[str, str]]): The list of filaments to display.
            kwargs: See Container.__init__()
        """
        self.client = client
        self.app = app
        self.my_parent: SimpleSettingsParent = parent
        self.filaments = filaments
        self.present_tags: list[str] = ["", "", "", ""]
        self.search_term: str = ""

        SimpleSettings.__init__(self, client=client, parent=None, dialog_key="filaments", title="Filaments", button_mode=ButtonMode.CLOSE, width=f"{DIALOG_WIDTH}px", custom_button_label="OK") # pyright: ignore[reportUnknownMemberType]

        list_container = gui.VBox(width=DIALOG_WIDTH)
        list_container.style.update({"overflow": "auto"}) # pyright: ignore[reportUnknownMemberType]

        # Contains a dict of "row index" -> row_box, so we can remove a row when the user clicks the delete button.
        # Note that "row index" starts at 1, because row 0 is the header row. The row index is a string because the keys of the dict must be strings.
        self.table_data: dict[str, Any] = {}
        self.sort_column_index = 1
        self.draw_table()

    def draw_table(self, sort_column_index: int|None = None):
        if sort_column_index is not None:
            self.sort_column_index = sort_column_index

        # TODO. Don't clear the entire dialog, just the table.
        self._central_container.empty()

        w: list[int] = [80, 120, 120, 20, 120, 220, 80]

        def make_header_clicked(col_index: int): # pyright: ignore[reportUnknownParameterType]
            def _onclick(widget): # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]
                del widget
                logger.info(f"Sorting by column {col_index}")
                # Nuke entire table and redraw it with the new sort order
                self.draw_table(sort_column_index=int(col_index))
            return _onclick # pyright: ignore[reportUnknownVariableType]

        def make_row_clicked(row_index: str): # pyright: ignore[reportUnknownParameterType]
            def _onclick(widget): # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]
                del widget
                logger.info(f"Clicked row {row_index}") # pyright: ignore[reportUnknownArgumentType]
                #container.remove_child(list_container)
                list_container.remove_child(self.table_data[row_index]) # pyright: ignore[reportUnknownMemberType]
            return _onclick # pyright: ignore[reportUnknownVariableType]

        #logger.info(self.filaments)

        headers = [
            ["Slot", "Maker", "Type", "⚪", "Color", "Weight", "Edit"],
        ]
        # {
        # 'id': 1,
        # 'uid': '04 55 57 4A B4 2A 81',
        # 'filament_description': 'Polyterra PLA',
        # 'color_name': 'Hotlip Red',
        # 'color_code': 'ff0000ff',
        # 'type_code': 'GFL99',
        # 'maker': 'Polyterra',
        # 'owner': 'Bart Simpson',
        # 'owner_serial': '0001',
        # 'weight': 0,
        # 'created_at': '2025-10-27 22:46:57.923315+00:00',
        # 'updated_at': '2026-03-24 21:42:41.074845+00:00',
        # }

        filaments_data: dict[str, str] = {}
        filament_path = Path(__file__).parent.parent.resolve() / "pybambu" / "filaments.json"
        with open(filament_path, "r") as f:
            filaments_data = json.load(f)

        filament_table_data: list[list[str]] = []
        for f in self.filaments:
            type: str = f.get("type_code", "")
            filament_description: str = ""
            if type in filaments_data:
                filament_description = filaments_data[type]
            else:
                filament_description = f.get("filament_description", "Unknown")
            weight = str(f.get("weight", ""))
            if len(str(weight)) > 0 and weight != "0":
                weight = weight + "g"
            else:
                weight = ""
            uid: str = f.get("uid", "")
            if uid in self.present_tags:
                slot_index = self.present_tags.index(uid)
                slot_index_str = str(slot_index+1)
            else:
                slot_index_str = ""
            filament = [
                slot_index_str,
                f.get("maker", ""),
                filament_description,
                f"#{f.get('color_code', 'ccc')}",
                f.get("color_name", ""),
                weight]
            filament_table_data.append(filament)

        # Compile table data with sorted rows.
        rows = headers
        filament_table_data.sort(key=lambda headers: headers[self.sort_column_index])
        for f in filament_table_data:
            f.append("Edit")
            rows.append(f)
        #logger.info(f"rows: {rows}")

        list_container = gui.VBox(width=DIALOG_WIDTH)
        list_container.style.update({"overflow": "auto"}) # pyright: ignore[reportUnknownMemberType]

        header_text_color = "#000000"
        header_background_color = "#dedede"
        header_highlight_color = "#cfcfcf"
        row_background_color = "#ffffff"
        row_highlight_color = "#eeeeee"

        for row_index, row in enumerate(rows):
            row_box = gui.HBox(height=20)
            row_box.style.update({"justify-content": "center", "align-items": "center", "background-color": row_background_color}) # pyright: ignore[reportUnknownMemberType]

            if row_index == 0:
                # Handle headers, all headers but the last one are clickable.
                # The last one is a label, not a button.
                for i, text in enumerate(row):
                    if i == len(row) - 1:
                        # We don't want the header above the button to be visible
                        # but must have text in it or else the table will collapse
                        header_text_color = header_background_color
                        hdr = gui.Label(text)
                    else:
                        hdr = gui.Button(text)
                        hdr.onclick.do(make_header_clicked(i))  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType] # i==4 too if you want

                    hdr.style.update({ # pyright: ignore[reportUnknownMemberType]
                        "display": "inline-block",
                        "width": str(w[i]) + "px",
                        "padding": "4px",
                        "text-align": "center",
                        "background-color": header_background_color,
                        "color": header_text_color,
                        "font-weight": "bold" if i == self.sort_column_index else "normal",
                        "border-radius": "4px",
                        "box-sizing": "border-box",
                    })

                    if i < len(row) - 1:
                        # Add hover to all headers but the last one.
                        hdr.attributes.update({ # pyright: ignore[reportUnknownMemberType]
                            "onmouseover": f"this.style.backgroundColor='{header_highlight_color}'; this.style.outline='1px solid #666';",
                            "onmouseout": f"this.style.backgroundColor='{header_background_color}'; this.style.outline='none'; this.style.cursor='default';",
                        })
                    row_box.append(hdr) # pyright: ignore[reportUnknownMemberType]

                list_container.append(row_box) # pyright: ignore[reportUnknownMemberType]
            else:
                # Filament rows
                for i, text in enumerate(row[:-1]):
                    if i == 3:
                        # Color column, show a filled circle with the color code
                        color_code = text
                        cell = widgets.Circle(radius=5, color=color_code) # pyright: ignore[reportUnknownVariableType]
                    else:
                        cell = gui.Label(text)
                        cell.style.update({ # pyright: ignore[reportUnknownMemberType]
                            "display": "inline-block",
                            "width": str(w[i]) + "px",
                            "text-align": "center",
                            "box-sizing": "border-box",
                        })
                        # Add a hover effect to the row
                        row_box.attributes.update({ # pyright: ignore[reportUnknownMemberType]
                            "onmouseover": f"this.style.backgroundColor='{row_highlight_color}'; this.style.outline='1px solid #666';",
                            "onmouseout": f"this.style.backgroundColor='{row_background_color}'; this.style.outline='none'; this.style.cursor='default';",
                        })
                    row_box.append(cell) # pyright: ignore[reportUnknownMemberType]

                # TODO: Replace with IconButton
                # Button column with a pencil (last column)
                btn = gui.Button("✏️")
                btn.style.update({ # pyright: ignore[reportUnknownMemberType]
                    "width": str(w[-1]) + "px",
                    "text-align": "center",
                    "display": "inline-block",
                    "box-sizing": "border-box",
                })
                btn.onclick.do(make_row_clicked(str(row_index))) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
                row_box.append(btn) # pyright: ignore[reportUnknownMemberType]
                list_container.append(row_box, f"row:{row_index}") # pyright: ignore[reportUnknownMemberType]
                self.table_data[str(row_index)] = row_box # pyright: ignore[reportUnknownMemberType]

        container = gui.HBox()
        container.append(list_container, key="filament_list") # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(container, key="container") # pyright: ignore[reportUnknownMemberType]

        self.add_dotted_line()
        self.search_field = gui.TextInput(single_line=True, width=200, height=20, hint="Filter...")
        if len(self.search_term) > 0:
            self.search_field.set_value(self.search_term) # pyright: ignore[reportUnknownMemberType]
        self.search_field.onkeyup.do(self.on_search_key) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]

        self._central_container.append(self.search_field, key="search_field") # pyright: ignore[reportUnknownMemberType]
        self.add_dotted_line()
        self.filter_filaments()

    def on_search_key(self, widget: gui.TextInput, search_term:str, keycode: int): # pyright: ignore[reportUnknownParameterType]
        logger.info(f"Search term: {search_term}, keycode: {keycode}")
        if str(keycode) == "27":  # Escape key
            logger.info("⚪⚪⚪⚪⚪")
            search_term = ""
            # This is weird, but the TextInput doesn't clear when we set the value to an empty string, so we have to set it to a space first.
            widget.text = " " # pyright: ignore[reportUnknownMemberType]
            widget.text = "" # pyright: ignore[reportUnknownMemberType]
        self.search_term = search_term
        self.filter_filaments()

    def filter_filaments(self):
        search_term = self.search_term
        logger.info(f"Filtering on '{search_term}'")
        for _, row_box in self.table_data.items(): # pyright: ignore[reportUnknownMemberType]
            row_text = " ".join([child.get_text().lower() for child in row_box.children.values() if isinstance(child, gui.Label)]) # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
            if search_term.lower() in row_text:
                row_box.style.update({"display": "flex"}) # pyright: ignore[reportUnknownMemberType]
            else:
                row_box.style.update({"display": "none"}) # pyright: ignore[reportUnknownMemberType]


    def user_action(self, key: str):
        match key:
            case _:
                logger.warning(f"No action defined for key {key}")

    def update_shelf_state(self, shelf: messages.FilamentShelf):
        """Update the shelf state in the filament dialog."""
        self.present_tags = ["", "", "", ""]
        for i in range(shelf.slot_count):
            slot = shelf.slot(i)
            if slot.tag_present():
                tag: Tag|None = slot.tag
                assert tag is not None
                self.present_tags[i] = tag.uid
        self.draw_table(self.sort_column_index)

    def focus_filter_field(self):
        # TODO: Does not work
        id = str(self.search_field.attributes["id"]) # pyright: ignore[reportUnknownArgumentType]
        js = f"""
        setTimeout(function() {{
            var el = document.getElementById('{id}');
            if (el) {{ el.focus(); }}
        }}, 0);
        """
        self.app.execute_javascript(js) # pyright: ignore[reportUnknownMemberType]