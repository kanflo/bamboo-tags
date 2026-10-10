"""The dialog for viewing filaments"""

import logging
import threading
from operator import le
from pathlib import Path
from typing import Any

from flask import json
from remi import gui
from remi.gui import *
from remi import App

from remiapp import widgets
from remiapp.filamenteditdialog import FilamentEditDialog
from remiapp.tagdialog import write_tag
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
        # The tags present in each slot, used for writing edited filaments
        self.present_tag_objects: list[Tag|None] = [None, None, None, None]
        self.search_term: str = ""

        SimpleSettings.__init__(self, client=client, parent=None, dialog_key="filaments", title="Filaments", button_mode=ButtonMode.CLOSE, width=f"{DIALOG_WIDTH}px", custom_button_label="OK") # pyright: ignore[reportUnknownMemberType]

        list_container = gui.VBox(width=DIALOG_WIDTH)
        list_container.style.update({"overflow": "auto"}) # pyright: ignore[reportUnknownMemberType]

        # Contains a dict of "row index" -> row_box, so we can remove a row when the user clicks the delete button.
        # Note that "row index" starts at 1, because row 0 is the header row. The row index is a string because the keys of the dict must be strings.
        self.table_data: dict[str, Any] = {}
        self.sort_column_index = 1
        self.edit_dialog: FilamentEditDialog|None = None
        self.confirm_delete_dialog: SimpleSettings|None = None

        # The table is redrawn inside this container. The filter field is created once and never
        # re-rendered, re-creating it on every redraw made the browser drop its focus.
        self.table_container = gui.Container()
        self.table_container.style.update({"display": "block", "overflow": "auto"}) # pyright: ignore[reportUnknownMemberType]
        self._central_container.append(self.table_container, key="table_container") # pyright: ignore[reportUnknownMemberType]
        self.add_dotted_line()
        self.search_field = gui.TextInput(single_line=True, width=200, height=20, hint="Filter...")
        self.search_field.onkeyup.do(self.on_search_key) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        self._central_container.append(self.search_field, key="search_field") # pyright: ignore[reportUnknownMemberType]
        self.add_dotted_line()

        self.draw_table()

    def draw_table(self, sort_column_index: int|None = None):
        if sort_column_index is not None:
            self.sort_column_index = sort_column_index

        self.table_container.empty()
        self.table_data = {}

        w: list[int] = [80, 120, 120, 20, 120, 220, 80]

        def make_header_clicked(col_index: int): # pyright: ignore[reportUnknownParameterType]
            def _onclick(widget): # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]
                del widget
                logger.info(f"Sorting by column {col_index}")
                # Nuke entire table and redraw it with the new sort order
                self.draw_table(sort_column_index=int(col_index))
            return _onclick # pyright: ignore[reportUnknownVariableType]

        def make_row_clicked(filament: dict[str, Any]): # pyright: ignore[reportUnknownParameterType]
            def _onclick(widget): # pyright: ignore[reportMissingParameterType, reportUnknownParameterType]
                del widget
                logger.info(f"Editing filament {filament}")
                tag_present = filament.get("uid", "") in self.present_tags
                spool_weights: list[dict[str, Any]] = []
                response = self.client.exchange_message(messages.GetSpoolWeightsMessage())
                if isinstance(response, messages.GetSpoolWeightsResponse):
                    spool_weights = response.spool_weights
                else:
                    logger.error(f"Failed to get spool weights from backend: {response}")
                self.edit_dialog = FilamentEditDialog(self.client, parent=self, filament=filament, tag_present=tag_present, spool_weights=spool_weights)
                self.edit_dialog.show(self.app)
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

        filament_table_data: list[tuple[list[str], dict[str, Any]]] = []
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
            filament_table_data.append((filament, f))

        # Compile table data with sorted rows.
        rows = headers
        # The filament (database row) of each table row, index 0 is the header row
        row_filaments: list[dict[str, Any]] = [{}]
        filament_table_data.sort(key=lambda row: row[0][self.sort_column_index])
        for cells, f in filament_table_data:
            cells.append("Edit")
            rows.append(cells)
            row_filaments.append(f)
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
                btn.onclick.do(make_row_clicked(row_filaments[row_index])) # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
                row_box.append(btn) # pyright: ignore[reportUnknownMemberType]
                list_container.append(row_box, f"row:{row_index}") # pyright: ignore[reportUnknownMemberType]
                self.table_data[str(row_index)] = row_box # pyright: ignore[reportUnknownMemberType]

        container = gui.HBox()
        container.append(list_container, key="filament_list") # pyright: ignore[reportUnknownMemberType]
        self.table_container.append(container, key="container") # pyright: ignore[reportUnknownMemberType]
        self.filter_filaments()

    def on_search_key(self, widget: gui.TextInput, search_term:str, keycode: int): # pyright: ignore[reportUnknownParameterType]
        logger.info(f"Search term: {search_term}, keycode: {keycode}")
        if str(keycode) == "27":  # Escape key
            search_term = ""
            # Clear the field in the browser, an update from the server would re-render it and drop the focus
            id = str(widget.attributes["id"]) # pyright: ignore[reportUnknownArgumentType, reportUnknownMemberType]
            self.app.execute_javascript(f"var el = document.getElementById('{id}'); if (el) {{ el.value = ''; }}") # pyright: ignore[reportUnknownMemberType]
        # Keep the server side value in sync with the browser (onkeyup doesn't) without sending an update
        widget.disable_update() # pyright: ignore[reportUnknownMemberType]
        widget.set_value(search_term) # pyright: ignore[reportUnknownMemberType]
        widget.enable_update() # pyright: ignore[reportUnknownMemberType]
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


    def settings_ok(self, dialog: Any, dialog_key: str) -> bool:
        """The filament edit dialog was OK:ed, save the filament in the backend."""
        if dialog_key == "filament_delete":
            return self._delete_filament(dialog)
        if dialog_key != "filament_edit" or not isinstance(dialog, FilamentEditDialog):
            return True
        error = dialog.validate()
        if error is not None:
            dialog.show_error(error)
            return False
        filament = dialog.get_filament()
        if dialog.tag_present and dialog.tag_modified():
            # Writing the tag takes a while, do it in a thread and close the dialog when done
            dialog.disable_buttons()
            dialog.start_spinner("Writing filament tag...")
            t = threading.Thread(target=self._tag_writer_thread, args=(dialog, filament))
            t.daemon = True
            t.start()
            return False
        return self._save_filament(dialog, filament)

    def _tag_writer_thread(self, dialog: FilamentEditDialog, filament: dict[str, Any]):
        """Write the edited filament to its tag, then save it in the database and close the dialog."""
        uid = filament.get("uid", "")
        if uid not in self.present_tags:
            dialog.show_error("The spool was removed from the shelf")
            dialog.enable_buttons()
            return
        slot_index = self.present_tags.index(uid)
        old_tag = self.present_tag_objects[slot_index]
        assert old_tag is not None
        tag = Tag(uid)
        tag.copy(old_tag)
        tag.maker = filament["maker"]
        tag.type_code = filament["type_code"]
        tag.color_name = filament["color_name"]
        tag.color_code = filament["color_code"]
        tag.owner = filament["owner"]
        # Re-parse to get an updated filament description
        tag = Tag(uid, tag.data)

        logger.info(f"Writing tag {tag} in slot {slot_index}")
        error = write_tag(self.client, slot_index, tag)
        if error is not None:
            dialog.show_error(error)
            dialog.enable_buttons()
            return
        # Let the backend know about the new tag content, this also updates the database
        self.client.exchange_message(messages.TagFound(slot_index, tag))
        filament["filament_description"] = tag.filament_description
        if self._save_filament(dialog, filament):
            dialog.hide()
        else:
            dialog.enable_buttons()

    def _save_filament(self, dialog: FilamentEditDialog, filament: dict[str, Any]) -> bool:
        """Save the filament in the database and redraw the table. Returns True on success."""
        response = self.client.exchange_message(messages.UpdateFilamentMessage(filament))
        if not isinstance(response, messages.BackendResponse) or response.status != "OK":
            status = response.status if isinstance(response, messages.BackendResponse) else "no response"
            dialog.show_error(f"Failed to save filament ({status})")
            return False
        spool_weight = dialog.spool_weight_to_save()
        if spool_weight is not None:
            maker, type_code, empty_weight, overwrite = spool_weight
            logger.info(f"Saving empty spool weight {maker}/{type_code} = {empty_weight}g (overwrite: {overwrite})")
            self.client.exchange_message(messages.SaveSpoolWeightMessage(maker, type_code, empty_weight, overwrite))
        # Update our local copy and redraw the table
        for i, f in enumerate(self.filaments):
            if f.get("id") == filament.get("id"):
                self.filaments[i] = filament
                break
        self.edit_dialog = None
        self.draw_table(self.sort_column_index)
        return True

    def _delete_filament(self, confirm_dialog: SimpleSettings) -> bool:
        """The delete confirmation was OK:ed, delete the filament being edited from the database
        and close both the confirmation and the edit dialog."""
        edit_dialog = self.edit_dialog
        assert edit_dialog is not None
        filament_id = edit_dialog.filament.get("id")
        response = self.client.exchange_message(messages.DeleteFilamentMessage(filament_id))
        if not isinstance(response, messages.BackendResponse) or response.status != "OK":
            status = response.status if isinstance(response, messages.BackendResponse) else "no response"
            confirm_dialog.stop_spinner(f"Failed to delete filament ({status})")
            return False
        self.filaments = [f for f in self.filaments if f.get("id") != filament_id]
        self.draw_table(self.sort_column_index)
        # Each dialog restores the root widget it replaced, so close the confirmation (restoring
        # the edit dialog) and then the edit dialog (restoring this dialog). Returning False
        # keeps SimpleSettings from hiding the confirmation dialog a second time.
        confirm_dialog.hide()
        edit_dialog.hide()
        self.edit_dialog = None
        self.confirm_delete_dialog = None
        return False

    def settings_closed(self, dialog: Any, dialog_key: str, was_cancelled: bool):
        del dialog, was_cancelled
        if dialog_key == "filament_edit":
            self.edit_dialog = None
        elif dialog_key == "filament_delete":
            self.confirm_delete_dialog = None

    def user_action(self, key: str):
        match key:
            case "filament_delete":
                if self.edit_dialog is None:
                    return
                f = self.edit_dialog.filament
                self.confirm_delete_dialog = SimpleSettings(client=self.client, parent=self, dialog_key="filament_delete", title="Delete filament", button_mode=ButtonMode.CANCEL_OK, width="400px") # pyright: ignore[reportUnknownMemberType]
                self.confirm_delete_dialog.add_text(f"Delete {f.get('maker', '')} {f.get('color_name', '')} (UID {f.get('uid', '')}) from the database?")
                self.confirm_delete_dialog.show(self.app)
            case _:
                logger.warning(f"No action defined for key {key}")

    def update_shelf_state(self, shelf: messages.FilamentShelf):
        """Update the shelf state in the filament dialog."""
        old_present_tags = self.present_tags
        self.present_tags = ["", "", "", ""]
        self.present_tag_objects = [None, None, None, None]
        for i in range(shelf.slot_count):
            slot = shelf.slot(i)
            if slot.tag_present():
                tag: Tag|None = slot.tag
                assert tag is not None
                self.present_tags[i] = tag.uid
                self.present_tag_objects[i] = tag
        # Shelf updates arrive often, only redraw when the slot column changes
        if self.present_tags != old_present_tags:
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