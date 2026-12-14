"""The Filaments page: the filament database"""

import logging
import time
from datetime import datetime, timezone
from typing import Any

from nicegui import run, ui

from datatypes.tag import Tag
import messages
from webapp.backendlink import link
from webapp.common import backend_ok, get_filaments, get_spool_weights, lookup_spool_weight, read_filament_types, \
    remaining_color, remaining_percent, write_tag
from webapp.widgets import FormDialog, Quiet, content, frame

logger = logging.getLogger(__name__)

# Seconds between fetching the filaments, for changes the backend does not report
REFETCH_INTERVAL = 30.0
# Fetch at most this often, the shelf changes every few seconds while printing
REFETCH_MIN_INTERVAL = 2.0

COLUMNS: list[dict[str, Any]] = [
    {"name": "slot", "label": "Slot", "field": "slot", "sortable": True, "align": "center", "style": "width: 3rem"},
    {"name": "color", "label": "Color", "field": "color_name", "sortable": True, "align": "left"},
    {"name": "maker", "label": "Maker", "field": "maker", "sortable": True, "align": "left",
     "classes": "gt-xs", "headerClasses": "gt-xs"},
    {"name": "type", "label": "Type", "field": "type", "sortable": True, "align": "left"},
    # Sorted by the share left, the cell shows the weight from the row
    {"name": "weight", "label": "Weight", "field": "sort_percent", "sortable": True, "align": "right"},
    # TODO: Remove when all tags have been rewritten in the new format
    {"name": "tag", "label": "Tag", "field": "old_tag", "sortable": True, "align": "center", "style": "width: 3rem"},
]

COLOR_CELL = r"""
<q-td :props="props">
  <div class="row items-center no-wrap q-gutter-sm">
    <div :style="{background: props.row.css_color}" class="spool w-5 h-5 shrink-0"></div>
    <span>{{ props.value }}</span>
  </div>
</q-td>
"""

# Old v1 tags are marked, the shelf rewrites them in the new format when it reads them
TAG_CELL = r"""
<q-td :props="props">
  <q-badge v-if="props.row.old_tag" color="warning" text-color="black" label="old"
           title="The tag is in the old v1 format, the shelf rewrites it when it is put in a slot" />
</q-td>
"""

WEIGHT_CELL = r"""
<q-td :props="props">
  <div v-if="props.row.weight">{{ props.row.weight }} g</div>
  <div v-if="props.row.percent != null" class="remaining-bar ml-auto" :title="props.row.percent + '% left'">
    <div :style="{width: props.row.percent + '%', background: props.row.ring_color}"></div>
  </div>
</q-td>
"""


class FilamentsPage:
    def __init__(self):
        self.filaments: list[dict[str, Any]] = []
        self.present_tags: list[str] = []
        self.version = -1
        # When the filaments were last fetched, and the link version then
        self.fetched_version = -1
        self.fetched_at: float = 0
        self.fetching = False
        self.types = read_filament_types()

        frame("Filaments", back=True)
        self.dialog_host = ui.element("div")
        with content():
            with ui.row().classes("w-full items-center gap-2"):
                self.search = ui.input(placeholder="Filter...").props("clearable outlined dense autofocus") \
                    .classes("flex-1 max-w-sm")
                self.search.on("keydown.esc", lambda: self.search.set_value(""))
                with self.search.add_slot("prepend"):
                    ui.icon("search")
                ui.space()
                self.count = ui.label("").classes("text-caption opacity-70")
            self.table = ui.table(columns=COLUMNS, rows=[], row_key="id", pagination={"rowsPerPage": 0, "sortBy": "slot"}) \
                .props("flat bordered hide-pagination binary-state-sort").classes("w-full cursor-pointer")
            self.table.add_slot("body-cell-color", COLOR_CELL)
            self.table.add_slot("body-cell-weight", WEIGHT_CELL)
            self.table.add_slot("body-cell-tag", TAG_CELL)
            self.table.on("rowClick", self._on_row_click)
            self.search.bind_value_to(self.table, "filter")
            ui.label("Click a filament to edit it.").classes("text-caption opacity-70")

    async def load(self):
        filaments = await run.io_bound(get_filaments, link.client)
        if filaments is None:
            ui.notify("Failed to get the filaments from the backend", type="negative")
            filaments = []
        self.filaments = filaments
        self.fetched_version = link.version
        self.fetched_at = time.time()
        await self.update()
        ui.timer(0.5, self.update)

    async def update(self):
        """Redraw when the tags in the shelf or the filaments change. The filaments are fetched again
        when the backend reports a change, eg. the weights after a print, and every REFETCH_INTERVAL
        for changes made elsewhere, eg. in another browser."""
        since = time.time() - self.fetched_at
        if not self.fetching and link.connected and \
                (link.version != self.fetched_version and since >= REFETCH_MIN_INTERVAL or since >= REFETCH_INTERVAL):
            self.fetching = True
            try:
                self.fetched_version = link.version
                self.fetched_at = time.time()
                filaments = await run.io_bound(get_filaments, link.client)
            finally:
                self.fetching = False
            if filaments is not None and filaments != self.filaments:
                self.filaments = filaments
                self.version = -1  # Redraw
        if link.version == self.version:
            return
        redraw = self.version == -1
        self.version = link.version
        present = self._present_tags()
        if present != self.present_tags or redraw:
            self.present_tags = present
            self.draw()

    @staticmethod
    def _present_tags() -> list[str]:
        shelf = link.shelf
        if shelf is None:
            return []
        uids = []
        for i in range(shelf.slot_count):
            slot = shelf.slot(i)
            tag = slot.tag if slot.tag_present() else None
            uids.append(tag.uid if tag is not None else "")
        return uids

    def draw(self):
        rows = []
        for f in self.filaments:
            uid = f.get("uid", "")
            type_code = f.get("type_code", "")
            color_code = str(f.get("color_code", "") or "ccc")
            weight = f.get("weight") or 0
            percent = remaining_percent(int(weight), f.get("initial_weight"))
            rows.append({
                "id": f.get("id"),
                "slot": self.present_tags.index(uid) + 1 if uid and uid in self.present_tags else None,
                "color_name": f.get("color_name", ""),
                # The color code is RRGGBBAA, the alpha is not shown
                "css_color": f"#{color_code[:6]}",
                "maker": f.get("maker", ""),
                "type": self.types.get(type_code, f.get("filament_description", "Unknown")),
                "weight": int(weight) if str(weight) not in ("", "0") else None,
                "percent": percent,
                "ring_color": remaining_color(percent) if percent is not None else "",
                "sort_percent": percent if percent is not None else -1,
                "old_tag": bool(f.get("old_tag_format")),
            })
        self.table.rows = rows
        self.table.update()
        total_kg = sum(row["weight"] or 0 for row in rows) / 1000
        old_tags = sum(1 for row in rows if row["old_tag"])
        self.count.text = f"{len(rows)} filament{'s' if len(rows) != 1 else ''}, {total_kg:.1f} kg" \
            + (f", {old_tags} old tag{'s' if old_tags != 1 else ''}" if old_tags else "")

    async def _on_row_click(self, e: Any):
        row = e.args[1]
        filament = next((f for f in self.filaments if f.get("id") == row["id"]), None)
        if filament is None:
            return
        spool_weights = await run.io_bound(get_spool_weights, link.client)
        dialog = FilamentEditDialog(self, filament, spool_weights)
        dialog.d.open()

    def filament_saved(self, filament: dict[str, Any]):
        for i, f in enumerate(self.filaments):
            if f.get("id") == filament.get("id"):
                self.filaments[i] = filament
                break
        self.draw()

    def filament_deleted(self, filament_id: Any):
        self.filaments = [f for f in self.filaments if f.get("id") != filament_id]
        self.draw()


class FilamentEditDialog:
    """Edit a filament in the filament database. The weight can always be edited, the other fields
    only when the filament's tag is in the shelf, as they are written to the tag.

    The remaining filament can be entered directly or computed from a measured spool weight and the
    empty spool weight. The empty spool weight defaults to the value known for the maker and filament type.
    Weighing a new spool or an empty spool teaches the empty spool weight, see spool_weight_to_save()."""

    STATE_IN_USE = "In use"
    STATE_NEW = "New, full spool"
    STATE_EMPTY = "Empty"
    DEFAULT_NOMINAL_WEIGHT = 1000
    # The filament keys stored on the tag
    TAG_KEYS = ["maker", "type_code", "color_name", "color_code"]

    def __init__(self, page: FilamentsPage, filament: dict[str, Any], spool_weights: list[dict[str, Any]]):
        self.page = page
        self.filament: dict[str, Any] = dict(filament)
        self.tag_present: bool = filament.get("uid", "") in page.present_tags
        self.spool_weights = spool_weights
        self.types = page.types
        self.quiet = Quiet()

        type_code = str(filament.get("type_code", ""))
        type_names = sorted(self.types.values())
        if type_code in self.types:
            selected = self.types[type_code]
        else:
            # In case our filament list is out of sync with the database
            selected = f"Unknown ({type_code})"
            type_names.insert(0, selected)
        color_code = str(filament.get("color_code", ""))
        if len(color_code) < 6:
            color_code = "000000"
        self.initial_color = f"#{color_code[:6]}".lower()

        empty = filament.get("empty_spool_weight")
        # The empty spool weight is "automatic" until the user types in it, then it no longer
        # follows the maker and filament type
        self.empty_auto: bool = empty is None
        if empty is None:
            empty = lookup_spool_weight(spool_weights, str(filament.get("maker", "")), type_code)
        weight = filament.get("weight", 0)
        initial = filament.get("initial_weight") or self.DEFAULT_NOMINAL_WEIGHT

        self.d = FormDialog(page.dialog_host, "Edit filament", width="34rem")
        with self.d.body:
            ui.label(f"UID {filament.get('uid', '')}").classes("text-caption opacity-70")
            with ui.element("div").classes("grid grid-cols-1 sm:grid-cols-2 gap-x-3 w-full"):
                self.maker = ui.input("Maker", value=str(filament.get("maker", "")), on_change=self._on_spool_changed)
                self.type = ui.select(type_names, label="Filament type", value=selected, with_input=True,
                                      on_change=self._on_spool_changed)
                self.color_name = ui.input("Color name", value=str(filament.get("color_name", "")))
                self.color = ui.color_input("Color", value=self.initial_color, preview=True)
            self.tag_inputs = [self.maker, self.type, self.color_name, self.color]
            if not self.tag_present:
                for element in self.tag_inputs:
                    element.disable()
                with ui.row().classes("items-center gap-1 no-wrap text-caption opacity-80"):
                    ui.icon("info", size="xs")
                    ui.label("Place the spool in the shelf to edit more than the weight")

            ui.label("Weight").classes("text-subtitle2 mt-3")
            self.spool_state = ui.select([self.STATE_IN_USE, self.STATE_NEW, self.STATE_EMPTY], label="Spool",
                                         value=self.STATE_IN_USE, on_change=self._on_spool_changed).classes("w-full")
            with ui.element("div").classes("grid grid-cols-2 gap-x-3 w-full"):
                self.measured = ui.input("Measured weight (g)", on_change=self._on_weight_changed)
                self.empty = ui.input("Empty spool (g)", value="" if empty is None else str(empty), on_change=self._on_weight_changed)
                self.nominal = ui.input("Full roll net weight (g)", value=str(initial), on_change=self._on_weight_changed) \
                    .tooltip("The filament on the roll when new, 100% left")
                self.weight = ui.input("Remaining (g)", value="" if weight in (None, 0, "0") else str(weight), on_change=self._on_weight_changed)
            self.info = ui.label("").classes("text-caption opacity-80")

        self.d.add_button("Delete", self.confirm_delete, left=True, color="negative")
        self.d.add_close_button()
        self.d.add_button("Save", self.save, primary=True)
        self._update_weights()

    def _selected_type_code(self) -> str:
        for code, name in self.types.items():
            if name == self.type.value:
                return code
        return str(self.filament.get("type_code", ""))

    def _int_field(self, element: ui.input, name: str) -> int|None:
        """Parse an optional non-negative integer field, raises ValueError with a message for the user"""
        value = str(element.value or "").strip()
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
        """Returns (remaining, empty spool weight, measured). Raises ValueError with a message for the user."""
        measured = self._int_field(self.measured, "Measured weight")
        empty = self._int_field(self.empty, "Empty spool weight")
        nominal = self._int_field(self.nominal, "Full roll net weight")
        remaining = self._int_field(self.weight, "Remaining")
        state = self.spool_state.value
        if measured is None:
            if state != self.STATE_IN_USE:
                raise ValueError("Enter the measured weight")
            return remaining, empty, False
        if state == self.STATE_EMPTY:
            return 0, measured, True
        if state == self.STATE_NEW:
            if nominal is None:
                raise ValueError("Enter the full roll net weight")
            if measured < nominal:
                raise ValueError("Measured weight is less than the full roll net weight")
            return nominal, measured - nominal, True
        if empty is None:
            raise ValueError("Enter the empty spool weight, or weigh the spool when new or empty")
        if measured < empty:
            raise ValueError("Measured weight is less than the empty spool weight")
        return measured - empty, empty, True

    def _has_measured(self) -> bool:
        return len(str(self.measured.value or "").strip()) > 0

    def _update_weights(self):
        """Update the computed weight fields and the info line from the current input"""
        state = self.spool_state.value
        has_measured = self._has_measured()
        self.nominal.set_enabled(state != self.STATE_EMPTY)
        self.empty.set_enabled(state == self.STATE_IN_USE or not has_measured)
        self.weight.set_enabled(state == self.STATE_IN_USE and not has_measured)
        try:
            remaining, empty, measured = self._compute_weights()
        except ValueError as e:
            self.info.text = str(e)
            return
        if measured:
            self.quiet.set(self.weight, "" if remaining is None else str(remaining))
            if state != self.STATE_IN_USE:
                self.quiet.set(self.empty, "" if empty is None else str(empty))
        if state == self.STATE_EMPTY:
            info = "The measured weight will be saved as the empty spool weight"
        elif state == self.STATE_NEW:
            info = "The empty spool weight is measured minus full roll net weight"
        elif measured:
            info = f"{remaining} g of filament left"
        elif self.empty_auto and empty is not None:
            info = "Empty spool weight from what is known about this maker"
        else:
            info = ""
        self.info.text = info

    def _on_weight_changed(self, e: Any):
        if self.quiet.active:
            return
        if e.sender is self.empty:
            self.empty_auto = False
        self._update_weights()

    def _on_spool_changed(self):
        """Spool state, maker or filament type changed"""
        if self.quiet.active:
            return
        if self.empty_auto:
            empty = lookup_spool_weight(self.spool_weights, str(self.maker.value), self._selected_type_code())
            self.quiet.set(self.empty, "" if empty is None else str(empty))
        self._update_weights()

    def validate(self) -> str|None:
        try:
            self._compute_weights()
        except ValueError as e:
            return str(e)
        return None

    def get_filament(self) -> dict[str, Any]:
        """The filament with the values from the dialog applied"""
        f = dict(self.filament)
        remaining, empty, measured = self._compute_weights()
        f["weight"] = remaining if remaining is not None else 0
        f["empty_spool_weight"] = empty
        if measured:
            f["weighed_at"] = datetime.now().astimezone(timezone.utc)
        initial = self._int_field(self.nominal, "Full roll net weight")
        if initial is not None and initial > 0:
            f["initial_weight"] = initial
        if not self.tag_present:
            return f
        f["maker"] = str(self.maker.value).strip()
        f["color_name"] = str(self.color_name.value).strip()
        color = str(self.color.value or "").lower()
        if color and color != self.initial_color:
            # Keep the alpha channel of the original color code, or make it opaque
            old = str(self.filament.get("color_code", ""))
            alpha = old[6:8] if len(old) == 8 else "ff"
            f["color_code"] = color.replace("#", "")[:6] + alpha
        for code, name in self.types.items():
            if name == self.type.value:
                f["type_code"] = code
                f["filament_description"] = name
                break
        return f

    def tag_modified(self) -> bool:
        f = self.get_filament()
        return any(str(f.get(k, "")) != str(self.filament.get(k, "")) for k in self.TAG_KEYS)

    def spool_weight_to_save(self) -> tuple[str, str, int, bool]|None:
        """The empty spool weight learned in this dialog, as (maker, type_code, empty weight, overwrite),
        or None if nothing should be saved. A weighed empty spool is exact and overwrites the known value,
        a weight derived from a new spool or entered by hand is only saved if nothing is known."""
        f = self.get_filament()
        empty = f.get("empty_spool_weight")
        maker = str(f.get("maker", "")).strip()
        type_code = str(f.get("type_code", ""))
        if empty is None or len(maker) == 0:
            return None
        state = self.spool_state.value
        if state == self.STATE_EMPTY and self._has_measured():
            return (maker, type_code, int(empty), True)
        if state == self.STATE_NEW and self._has_measured():
            return (maker, type_code, int(empty), False)
        if not self.empty_auto and lookup_spool_weight(self.spool_weights, maker, type_code) is None:
            return (maker, type_code, int(empty), False)
        return None

    async def save(self):
        error = self.validate()
        if error is not None:
            self.d.done(error)
            return
        filament = self.get_filament()
        self.d.set_buttons_enabled(False)
        if self.tag_present and self.tag_modified():
            self.d.busy("Writing filament tag...")
            error = await run.io_bound(self._write_tag, filament)
            if error is not None:
                self.d.done(error)
                self.d.set_buttons_enabled(True)
                return
        self.d.busy("Saving...")
        error = await run.io_bound(self._save, filament)
        if error is not None:
            self.d.done(error)
            self.d.set_buttons_enabled(True)
            return
        self.page.filament_saved(filament)
        self.d.close()
        ui.notify("Filament saved", type="positive")

    def _write_tag(self, filament: dict[str, Any]) -> str|None:
        """Write the edited filament to its tag. Returns an error message or None."""
        uid = filament.get("uid", "")
        present = FilamentsPage._present_tags()
        if uid not in present:
            return "The spool was removed from the shelf"
        slot_index = present.index(uid)
        shelf = link.shelf
        old_tag = shelf.slot(slot_index).tag if shelf is not None else None
        if old_tag is None:
            return "The spool was removed from the shelf"
        tag = Tag(uid)
        tag.copy(old_tag)
        tag.maker = filament["maker"]
        tag.type_code = filament["type_code"]
        tag.color_name = filament["color_name"]
        tag.color_code = filament["color_code"]
        # Re-parse to get an updated filament description
        tag = Tag(uid, tag.data)
        logger.info(f"Writing tag {tag} in slot {slot_index+1}")
        error = write_tag(link.client, slot_index, tag)
        if error is not None:
            return error
        # Let the backend know about the new tag content, which it sends to the printer. This also
        # updates the database.
        response = link.client.exchange_message(messages.TagFound(slot_index, tag))
        if not (isinstance(response, messages.BackendResponse) and response.status == "OK"):
            # Not an error for the dialog: the tag is written, and saving the filament next reports
            # a backend that does not answer. Newer shelf firmware reports the written tag too.
            logger.warning(f"The backend did not take the written tag: {response}")
        filament["filament_description"] = tag.filament_description
        return None

    def _save(self, filament: dict[str, Any]) -> str|None:
        """Save the filament in the database. Returns an error message or None."""
        ok, status = backend_ok(link.client.exchange_message(messages.UpdateFilamentMessage(filament)))
        if not ok:
            return f"Failed to save filament ({status})"
        spool_weight = self.spool_weight_to_save()
        if spool_weight is not None:
            maker, type_code, empty_weight, overwrite = spool_weight
            logger.info(f"Saving empty spool weight {maker}/{type_code} = {empty_weight}g (overwrite: {overwrite})")
            link.client.exchange_message(messages.SaveSpoolWeightMessage(maker, type_code, empty_weight, overwrite))
        return None

    def confirm_delete(self):
        f = self.filament
        confirm = FormDialog(self.page.dialog_host, "Delete filament", width="24rem")
        with confirm.body:
            ui.label(f"Delete {f.get('maker', '')} {f.get('color_name', '')} (UID {f.get('uid', '')}) from the database?")

        async def delete():
            confirm.set_buttons_enabled(False)
            confirm.busy("Deleting...")
            ok, status = backend_ok(await run.io_bound(link.client.exchange_message, messages.DeleteFilamentMessage(f.get("id"))))
            if not ok:
                confirm.done(f"Failed to delete filament ({status})")
                confirm.set_buttons_enabled(True)
                return
            self.page.filament_deleted(f.get("id"))
            confirm.close()
            self.d.close()
            ui.notify("Filament deleted", type="positive")

        confirm.add_close_button()
        confirm.add_button("Delete", delete, primary=True, color="negative")
        confirm.open()
