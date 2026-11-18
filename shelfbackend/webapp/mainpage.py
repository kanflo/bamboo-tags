"""The main page: the printer and the four slots of the shelf"""

import logging
from dataclasses import dataclass

from nicegui import run, ui

from datatypes.shelf import FilamentShelf
from settings import SettingType
import readerapi
from webapp.backendlink import link
from webapp.tagdialog import TagDialog
from webapp.widgets import content, frame, header_button

logger = logging.getLogger(__name__)

SLOT_COUNT = 4


@dataclass(frozen=True)
class SlotView:
    """What a slot card shows, cards are redrawn when this changes"""
    state: str  # init, notag, newtag, syncing, synced
    color_code: str = ""
    color_name: str = ""
    description: str = ""
    runout_warning: bool = False


def slot_view(shelf: FilamentShelf|None, index: int) -> SlotView:
    if shelf is None:
        return SlotView("init")
    slot = shelf.slot(index)
    if not slot.tag_present():
        return SlotView("notag")
    if not slot.tag_valid():
        return SlotView("newtag", runout_warning=slot.runout_warning)
    return SlotView("syncing" if slot.is_syncing else "synced", slot.get_color_code(), slot.get_color_name(),
                    slot.get_filament_description(), slot.runout_warning)


def printer_status(shelf: FilamentShelf|None) -> tuple[str, str|None]:
    """The printer name and its state (printing/idle) if known"""
    if shelf is None or not shelf.printer_is_connected:
        return "Printer offline", None
    if shelf.is_printing is None:
        return shelf.printer_name, None
    return shelf.printer_name, "Printing" if shelf.is_printing else "Idle"


class MainPage:
    def __init__(self):
        self.views: list[SlotView|None] = [None] * SLOT_COUNT
        self.developer_mode: bool|None = None
        self.erasing: set[int] = set()
        self.version = -1

        header = frame()
        self.title = header.title
        with header.after_title:
            self.status_chip = ui.chip("", color="white").props("dense outline")
        with header.right:
            header_button("Filaments", "inventory_2", lambda: ui.navigate.to("/filaments"))
            header_button("Settings", "settings", lambda: ui.navigate.to("/settings"))

        self.dialog_host = ui.element("div")
        with content():
            self.grid = ui.element("div").classes("grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 w-full")
        self.update()
        ui.timer(0.3, self.update)

    def update(self):
        if link.version == self.version and link.developer_mode == self.developer_mode:
            return
        self.version = link.version
        shelf = link.shelf
        name, state = printer_status(shelf)
        self.title.text = name
        self.status_chip.text = state or ""
        self.status_chip.visible = state is not None
        self.status_chip.props(f"icon={'print' if state == 'Printing' else 'bedtime'}")

        views = [slot_view(shelf, i) for i in range(SLOT_COUNT)]
        if views != self.views or link.developer_mode != self.developer_mode:
            for i, view in enumerate(views):
                if view != self.views[i]:
                    self.erasing.discard(i)
            self.views = list(views)
            self.developer_mode = link.developer_mode
            self.draw_slots()

    def draw_slots(self):
        self.grid.clear()
        with self.grid:
            for i, view in enumerate(self.views):
                assert view is not None
                self.slot_card(i, view)

    def slot_card(self, index: int, view: SlotView):
        has_tag = view.state in ("newtag", "syncing", "synced")
        with ui.card().classes("slot-card items-center text-center gap-2 p-4 min-h-[260px]"):
            with ui.row().classes("w-full items-center justify-center gap-2 no-wrap"):
                ui.label(f"Slot {index+1}").classes("text-subtitle2 uppercase tracking-wider opacity-70")
                if view.state in ("init", "syncing") or index in self.erasing:
                    ui.spinner(size="1.1em", color="primary").tooltip("Syncing with the printer" if view.state == "syncing" else "")

            if view.state in ("synced", "syncing"):
                color = f"#{view.color_code}" if view.color_code else "#ccc"
                with ui.element("div").classes("spool w-24 h-24 sm:w-28 sm:h-28").style(f"background: {color}"):
                    ui.element("div").classes("spool-hole w-8 h-8")
                ui.label(view.color_name or "Unnamed color").classes("text-subtitle1 font-medium leading-tight")
                ui.label(view.description).classes("text-caption opacity-70 leading-tight")
            elif view.state == "newtag":
                with ui.element("div").classes("spool w-24 h-24 sm:w-28 sm:h-28").style("background: #eee"):
                    ui.icon("new_label", size="md", color="grey-7")
                ui.label("New tag").classes("text-subtitle1 font-medium")
                ui.label("Not written yet").classes("text-caption opacity-70")
            else:
                with ui.element("div").classes("spool spool-empty w-24 h-24 sm:w-28 sm:h-28 opacity-40"):
                    pass
                ui.label("Empty" if view.state == "notag" else "Loading...").classes("text-subtitle1 opacity-50")

            if view.runout_warning:
                ui.badge("Will run out", color="negative").props("rounded").classes("px-2")

            ui.space()
            if has_tag:
                with ui.row().classes("gap-1 justify-center"):
                    if view.state == "newtag":
                        ui.button("Write tag", icon="edit", on_click=lambda i=index: self.edit_tag(i)).props("no-caps unelevated no-wrap dense padding='4px 12px'")
                    else:
                        ui.button(icon="edit", on_click=lambda i=index: self.edit_tag(i)).props("flat round").tooltip("Edit tag")
                    if self.developer_mode and view.state != "newtag":
                        ui.button(icon="cleaning_services", on_click=lambda i=index: self.erase_tag(i)) \
                            .props("flat round color=negative").tooltip("Erase tag")

    async def edit_tag(self, index: int):
        shelf = link.shelf
        tag = shelf.slot(index).tag if shelf is not None else None
        if tag is None:
            ui.notify(f"No tag in slot {index+1}", type="warning")
            return
        await TagDialog(self.dialog_host, index, tag).open()

    async def erase_tag(self, index: int):
        """Developer mode: erase the tag so that it reads as unwritten. The shelf reports the
        unwritten tag to the backend, which pushes the new state to us."""
        address = await run.io_bound(link.client.get_setting, SettingType.SHELF_ADDRESS)
        if address is None:
            ui.notify("Cannot erase the tag, the shelf address is not set", type="negative")
            return
        self.erasing.add(index)
        self.draw_slots()
        if not await run.io_bound(readerapi.ReaderAPI(address).erase_tag, index+1):
            ui.notify(f"Failed to erase the tag in slot {index+1}", type="negative")
            self.erasing.discard(index)
            self.draw_slots()
