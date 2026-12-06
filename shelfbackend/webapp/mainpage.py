"""The main page: the printer and the four slots of the shelf"""

import logging
import time
from dataclasses import dataclass, replace
from typing import Any

from nicegui import run, ui

from datatypes.shelf import FilamentShelf
from datatypes.slot import READER_ABSENT, READER_DISABLED, READER_FAILING, READER_OK
from settings import SettingType
import readerapi
import shelfdiscovery
from webapp.backendlink import link
from webapp.common import FRESH_ROLL_FILAMENT_WEIGHT, get_filaments, remaining_color, remaining_percent, update_setting
from webapp.tagdialog import TagDialog
from webapp.widgets import FormDialog, attention_badge, content, frame, header_button

logger = logging.getLogger(__name__)

SLOT_COUNT = 4
# Seconds between fetching the remaining weights, they change after a print job without a shelf update
WEIGHTS_INTERVAL = 30.0
# Seconds between asking the backend for the shelf address while there is none
ADDRESS_INTERVAL = 5.0
# How often the guide looks for shelves on the network, in seconds
SHELF_SEARCH_INTERVAL = 10.0

# Shown instead of the slots while the backend has no shelf address, on a new installation
CONNECT_GUIDE = """
1. **Install the firmware** on the shelf over USB, see *Installing on a new shelf* in
   `esp32-tags/README.md`.
2. **Connect the shelf to your WiFi.** Power it on, the green LEDs light up one after the other
   while it waits. On your phone, open the *ESP SoftAP Prov* app and pick the shelf's hotspot,
   `bambootags-xxxxxx`. Then choose your WiFi network and enter its password. When all green
   LEDs blink briefly every 2 seconds, the shelf is on your WiFi.
3. **Wait a moment.** The backend looks for shelves on your network and connects to yours by
   itself. This page then shows its slots.

If you have more than one shelf, choose yours below. "Blink" lights the LEDs of the shelf you
picked. If your shelf is on another network, enter its address.
"""


@dataclass(frozen=True)
class SlotView:
    """What a slot card shows, cards are redrawn when this changes"""
    state: str  # init, notag, newtag, syncing, synced
    color_code: str = ""
    color_name: str = ""
    description: str = ""
    runout_warning: bool = False
    # Remaining filament in grams, None if not known
    weight: int|None = None
    # Filament on the full roll in grams
    initial_weight: int = FRESH_ROLL_FILAMENT_WEIGHT
    # The state of the slot's tag reader, see datatypes/slot.py, and since when (time.time())
    reader_state: str = READER_OK
    reader_since: float = 0


def slot_view(shelf: FilamentShelf|None, index: int, weights: dict[str, tuple[int, int]]) -> SlotView:
    if shelf is None:
        return SlotView("init")
    slot = shelf.slot(index)
    return replace(tag_view(shelf, index, weights), reader_state=slot.reader_state, reader_since=slot.reader_state_since)


def tag_view(shelf: FilamentShelf, index: int, weights: dict[str, tuple[int, int]]) -> SlotView:
    slot = shelf.slot(index)
    if not slot.tag_present():
        return SlotView("notag")
    if not slot.tag_valid():
        return SlotView("newtag", runout_warning=slot.runout_warning)
    tag = slot.tag
    weight, initial = weights.get(tag.uid, (None, FRESH_ROLL_FILAMENT_WEIGHT)) if tag is not None else (None, FRESH_ROLL_FILAMENT_WEIGHT)
    return SlotView("syncing" if slot.is_syncing else "synced", slot.get_color_code(), slot.get_color_name(),
                    slot.get_filament_description(), slot.runout_warning, weight, initial)


def swatch_svg(color: str, percent: int|None) -> str:
    """A filled circle in the filament color inside a ring showing the remaining filament, a full
    ring is a full roll. The ring starts at the top and runs clockwise."""
    if percent is None:
        arc = ""
    else:
        arc_color = remaining_color(percent)
        # pathLength=100 makes the dash length the percentage
        arc = (f'<circle cx="50" cy="50" r="44" fill="none" stroke="{arc_color}" stroke-width="8" '
               f'stroke-linecap="round" pathLength="100" stroke-dasharray="{percent} 100" '
               f'transform="rotate(-90 50 50)"/>')
        if percent >= 100:
            arc = arc.replace(' stroke-linecap="round"', "")
    return (f'<svg viewBox="0 0 100 100" class="swatch" role="img">'
            f'<circle class="swatch-track" cx="50" cy="50" r="44" fill="none" stroke-width="8"/>'
            f'{arc}'
            f'<circle class="swatch-fill" cx="50" cy="50" r="33" fill="{color}"/>'
            f'</svg>')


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
        # Remaining filament in grams by tag uid
        self.weights: dict[str, tuple[int, int]] = {}
        self.weights_fetched: float = 0
        self.weights_version = -1
        self.fetching = False

        header = frame()
        self.title = header.title
        with header.after_title:
            # White on a translucent white, readable on the header color in light and dark mode
            self.status_chip = ui.chip("", color=None, text_color="white").props("dense").classes("header-chip")
        with header.right:
            header_button("Filaments", "inventory_2", lambda: ui.navigate.to("/filaments"))
            settings_button = header_button("Settings", "settings", lambda: ui.navigate.to("/settings"))
            # Not logged in to Bambu Cloud, so print jobs are not subtracted from the weights,
            # or newer shelf firmware is available
            self.settings_badge = attention_badge(settings_button)

        self.dialog_host = ui.element("div")
        with content():
            with ui.card().classes("w-full gap-2 p-4 sm:p-6") as self.guide:
                with ui.row().classes("items-center gap-2 no-wrap"):
                    ui.icon("link", size="sm", color="primary")
                    ui.label("Connect your shelf").classes("text-h6")
                ui.markdown(CONNECT_GUIDE).classes("text-body2")
                # Shown when there are several shelves, the backend picks a single one by itself
                with ui.row().classes("items-center gap-2 w-full") as self.shelf_chooser:
                    self.shelf_select = ui.select({}, label="Shelves found").classes("min-w-64")
                    ui.button("Blink", icon="highlight", on_click=self.identify_chosen) \
                        .props("no-caps flat").tooltip("Blink the LEDs of this shelf, to tell your shelves apart")
                    self.use_button = ui.button("Use this shelf", icon="check", on_click=self.use_chosen).props("no-caps unelevated")
                self.shelf_chooser.visible = False
                with ui.row().classes("items-center gap-3"):
                    ui.button("Enter an address", icon="edit", on_click=lambda: ui.navigate.to("/settings?choose_shelf=true")) \
                        .props("no-caps flat")
                    with ui.row().classes("items-center gap-2 no-wrap opacity-70"):
                        ui.spinner(size="1em")
                        self.guide_status = ui.label("Looking for your shelf").classes("text-caption")
            self.guide.visible = False
            self.grid = ui.element("div").classes("grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 w-full")
        # The shelf address, None until the backend has one, and when it was last asked for
        self.shelf_address: str|None = None
        self.address_checked: float = 0
        self.checking_address = False
        # The shelves on the network while there is no shelf address, and when they were looked for
        self.shelves_found: list[str] = []
        self.shelves_searched: float = 0
        self.searching_shelves = False
        self.weights_changed = False
        ui.timer(0.3, self.update)

    async def update(self):
        self.settings_badge.visible = link.needs_attention
        await self.check_address()
        await self.fetch_weights()
        if link.version == self.version and link.developer_mode == self.developer_mode and not self.weights_changed:
            return
        self.weights_changed = False
        self.version = link.version
        shelf = link.shelf
        name, state = printer_status(shelf)
        self.title.text = name
        self.status_chip.text = state or ""
        self.status_chip.visible = state is not None
        self.status_chip.props(f"icon={'print' if state == 'Printing' else 'bedtime'}")

        views = [slot_view(shelf, i, self.weights) for i in range(SLOT_COUNT)]
        if views != self.views or link.developer_mode != self.developer_mode:
            for i, view in enumerate(views):
                if view != self.views[i]:
                    self.erasing.discard(i)
            self.views = list(views)
            self.developer_mode = link.developer_mode
            self.draw_slots()

    async def check_address(self):
        """Ask the backend for the shelf address until it has one, and show the guide meanwhile"""
        if self.shelf_address or self.checking_address or not link.connected:
            return
        if time.time() - self.address_checked < ADDRESS_INTERVAL:
            return
        self.checking_address = True
        try:
            self.address_checked = time.time()
            address = await run.io_bound(link.client.get_setting, SettingType.SHELF_ADDRESS)
        except Exception as e:
            logger.error("Failed to get the shelf address", exc_info=e)
            return
        finally:
            self.checking_address = False
        self.shelf_address = address or None
        no_shelf = self.shelf_address is None
        self.guide.visible = no_shelf
        self.grid.visible = not no_shelf
        if no_shelf:
            await self.find_shelves()

    async def find_shelves(self):
        """Look for shelves on the network, and offer them when there are several. With one, the
        backend uses it by itself."""
        if self.searching_shelves or time.time() - self.shelves_searched < SHELF_SEARCH_INTERVAL:
            return
        self.searching_shelves = True
        try:
            shelves = await run.io_bound(shelfdiscovery.find_shelves, 3.0)
        finally:
            self.searching_shelves = False
            self.shelves_searched = time.time()
        if shelves is None:
            self.guide_status.text = "Cannot look for shelves (zeroconf is missing), enter the address of your shelf"
            return
        self.shelves_found = shelves
        if len(shelves) == 0:
            self.guide_status.text = "Looking for your shelf"
        elif len(shelves) == 1:
            self.guide_status.text = f"Found {shelves[0]}, connecting to it"
        else:
            self.guide_status.text = f"Found {len(shelves)} shelves, choose yours"
        self.shelf_chooser.visible = len(shelves) > 1
        if len(shelves) > 1:
            current = self.shelf_select.value
            self.shelf_select.set_options(shelves, value=current if current in shelves else None)

    async def identify_chosen(self):
        address = self.shelf_select.value
        if not address:
            ui.notify("Choose a shelf first")
            return
        if not await run.io_bound(readerapi.ReaderAPI(address).identify):
            ui.notify(f"{address} did not answer", type="negative")

    async def use_chosen(self):
        address = self.shelf_select.value
        if not address:
            ui.notify("Choose a shelf first")
            return
        self.use_button.set_enabled(False)
        self.guide_status.text = f"Connecting to {address}"
        ok = await run.io_bound(update_setting, link.client, SettingType.SHELF_ADDRESS, address)
        self.use_button.set_enabled(True)
        if not ok:
            ui.notify("Failed to set the shelf address in the backend", type="negative")
            return
        # Shows the slots at once instead of after ADDRESS_INTERVAL
        self.address_checked = 0
        await self.check_address()

    async def fetch_weights(self):
        """Fetch the remaining weights when the shelf changed (eg. a new tag) and every WEIGHTS_INTERVAL"""
        if self.fetching or not link.connected:
            return
        if link.version == self.weights_version and time.time() - self.weights_fetched < WEIGHTS_INTERVAL:
            return
        self.fetching = True
        try:
            self.weights_version = link.version
            self.weights_fetched = time.time()
            filaments: list[dict[str, Any]]|None = await run.io_bound(get_filaments, link.client)
        finally:
            self.fetching = False
        if filaments is None:
            return
        weights: dict[str, tuple[int, int]] = {}
        for f in filaments:
            try:
                weights[str(f["uid"])] = (int(f.get("weight") or 0), int(f.get("initial_weight") or FRESH_ROLL_FILAMENT_WEIGHT))
            except (KeyError, TypeError, ValueError):
                continue
        if weights != self.weights:
            self.weights = weights
            self.weights_changed = True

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
                # The color code is RRGGBBAA, the alpha is not shown
                color = f"#{view.color_code[:6]}" if view.color_code else "#ccc"
                percent = remaining_percent(view.weight, view.initial_weight)
                swatch = ui.html(swatch_svg(color, percent)).classes("w-24 h-24 sm:w-28 sm:h-28")
                swatch.tooltip("Remaining filament not known" if percent is None else f"{view.weight} g left, {percent}% of a {view.initial_weight} g roll")
                ui.label(view.color_name or "Unnamed color").classes("text-subtitle1 font-medium leading-tight")
                ui.label(view.description).classes("text-caption opacity-70 leading-tight")
                if percent is not None:
                    ui.label(f"{percent}% · {view.weight} g").classes("text-caption opacity-70 leading-tight")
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
            self.reader_status(index, view)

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

    # A little larger than the default badge, to be seen from across the room
    READER_BADGE_CLASSES = "text-sm px-3 py-1"

    def reader_status(self, index: int, view: SlotView):
        """A badge for a slot whose tag reader has problems, with Try again for a disabled one"""
        since = time.strftime("%H:%M", time.localtime(view.reader_since)) if view.reader_since else None
        if view.reader_state == READER_DISABLED:
            with ui.column().classes("items-center gap-1"):
                ui.badge("Reader disabled", color="negative").props("rounded").classes(self.READER_BADGE_CLASSES) \
                    .tooltip("The tag reader failed over and over" + (f", disabled at {since}" if since else "")
                             + ". The shelf tries it again after a while.")
                ui.button("Try again", icon="refresh", on_click=lambda i=index: self.enable_reader(i)) \
                    .props("no-caps flat dense color=primary padding='0 6px'")
        elif view.reader_state == READER_FAILING:
            ui.icon("warning", color="warning").tooltip("The tag reader has errors" + (f" since {since}" if since else ""))
        elif view.reader_state == READER_ABSENT:
            ui.badge("No reader", color="grey").props("rounded").classes(self.READER_BADGE_CLASSES) \
                .tooltip("The tag reader of this slot did not start, check its cable")

    async def enable_reader(self, index: int):
        """Try a disabled tag reader again. The shelf reports the new state to the backend, which
        pushes it to us."""
        address = await run.io_bound(link.client.get_setting, SettingType.SHELF_ADDRESS)
        if address is None:
            ui.notify("Cannot reach the shelf, its address is not set", type="warning")
            return
        if not await run.io_bound(readerapi.ReaderAPI(address).set_reader_enabled, index + 1, True):
            ui.notify(f"Failed to enable the tag reader of slot {index + 1}", type="negative")

    async def edit_tag(self, index: int):
        shelf = link.shelf
        tag = shelf.slot(index).tag if shelf is not None else None
        if tag is None:
            ui.notify(f"No tag in slot {index+1}", type="warning")
            return
        await TagDialog(self.dialog_host, index, tag).open()

    def erase_tag(self, index: int):
        """Developer mode: erase the tag so that it reads as unwritten, after asking. The shelf
        reports the unwritten tag to the backend, which pushes the new state to us."""
        view = self.views[index]
        filament = " ".join(t for t in (view.color_name, view.description) if t) if view is not None else ""
        confirm = FormDialog(self.dialog_host, "Erase tag", width="24rem")
        with confirm.body:
            ui.label(f"Erase the tag in slot {index+1}" + (f" ({filament})" if filament else "") + "?")
            ui.label("Its filament data is removed from the tag, it then reads as a new tag.").classes("text-caption opacity-70")

        async def erase():
            confirm.set_buttons_enabled(False)
            confirm.busy("Erasing...")
            address = await run.io_bound(link.client.get_setting, SettingType.SHELF_ADDRESS)
            if address is None:
                confirm.done("Cannot erase the tag, the shelf address is not set")
                confirm.set_buttons_enabled(True)
                return
            self.erasing.add(index)
            self.draw_slots()
            if not await run.io_bound(readerapi.ReaderAPI(address).erase_tag, index+1):
                self.erasing.discard(index)
                self.draw_slots()
                confirm.done(f"Failed to erase the tag in slot {index+1}")
                confirm.set_buttons_enabled(True)
                return
            confirm.close()

        confirm.add_close_button()
        confirm.add_button("Erase", erase, primary=True, color="negative")
        confirm.open()
