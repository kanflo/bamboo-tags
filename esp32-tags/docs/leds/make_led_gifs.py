"""Draws the shelf LED patterns as animated GIFs, with the timings from main/leds.c and wifi.c.
Each slot has its green and red LED side by side, green to the left.

Needs Pillow. Run from anywhere: python make_led_gifs.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent
SLOTS = 4
SCALE = 2  # Draw at twice the size for smooth circles, then shrink

BG = (32, 33, 36)
SHELF = (58, 60, 64)
TEXT = (170, 170, 170)
GREEN_ON, GREEN_OFF = (60, 230, 90), (30, 62, 38)
RED_ON, RED_OFF = (255, 60, 50), (70, 30, 30)

ALL = [True] * SLOTS
NONE = [False] * SLOTS


def font(size: int):
    for name in ("DejaVuSans.ttf", "Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def draw_frame(green: list[bool], red: list[bool], slots: int) -> Image.Image:
    s = SCALE
    slot_w, pad = 70 * s, 10 * s
    w, h = slots * slot_w + 2 * pad, 72 * s
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((pad // 2, pad // 2, w - pad // 2, h - pad // 2), radius=8 * s, fill=SHELF)
    f = font(12 * s)
    r = 10 * s
    for i in range(slots):
        cx = pad + i * slot_w + slot_w // 2
        # Side by side, green to the left
        cy = 30 * s
        for x, on, on_c, off_c in ((cx - 14 * s, green[i], GREEN_ON, GREEN_OFF), (cx + 14 * s, red[i], RED_ON, RED_OFF)):
            if on:
                # A soft glow around a lit LED
                d.ellipse((x - r - 4 * s, cy - r - 4 * s, x + r + 4 * s, cy + r + 4 * s),
                          fill=tuple((c + b) // 2 for c, b in zip(on_c, SHELF)))
            d.ellipse((x - r, cy - r, x + r, cy + r), fill=on_c if on else off_c)
        label = f"Slot {i + 1}" if slots > 1 else "Slot"
        d.text((cx, 56 * s), label, fill=TEXT, font=f, anchor="mm")
    return img.resize((w // s, h // s), Image.LANCZOS)


def save(name: str, steps: list[tuple[int, list[bool], list[bool]]], slots: int = SLOTS):
    """steps: (duration in ms, green LEDs, red LEDs)"""
    frames = [draw_frame(g, r, slots) for _, g, r in steps]
    frames[0].save(OUT / f"{name}.gif", save_all=True, append_images=frames[1:],
                   duration=[ms for ms, _, _ in steps], loop=0, optimize=True)
    print(f"{name}.gif: {sum(ms for ms, _, _ in steps)} ms")


def first(n: int) -> list[bool]:
    return [i < n for i in range(SLOTS)]


def last(n: int) -> list[bool]:
    return [i >= SLOTS - n for i in range(SLOTS)]


def chase(short: int, long: int, green: bool, red: bool):
    """Light the slots one after the other, then turn them off one after the other"""
    steps = []
    for n in range(1, SLOTS + 1):
        on = first(n)
        steps.append((long if n == SLOTS else short, on if green else NONE, on if red else NONE))
    for n in range(1, SLOTS + 1):
        on = last(SLOTS - n)
        steps.append((long if n == SLOTS else short, on if green else NONE, on if red else NONE))
    return steps


def slot_pattern(green: str, red: str, step_ms: int = 83):
    """A slot pattern from leds.c, '-' is on, '_' is off, one character per step"""
    steps = []
    for g, r in zip(green, red):
        g_on, r_on = g == "-", r == "-"
        if steps and steps[-1][1] == [g_on] and steps[-1][2] == [r_on]:
            steps[-1] = (steps[-1][0] + step_ms, [g_on], [r_on])
        else:
            steps.append((step_ms, [g_on], [r_on]))
    return steps


# Patterns for the whole shelf (led_global_state_t)
save("wifi-setup", chase(50, 500, green=True, red=False))
save("wifi-connecting", chase(100, 1000, green=True, red=True))
save("waiting-for-backend", [(100, ALL, NONE), (1900, NONE, NONE)])
save("backend-unreachable", [(50, NONE, ALL), (1000, NONE, NONE)])
save("updating", [(500, ALL, NONE), (500, NONE, NONE)])
def sweep(step_ms: int, sweeps: int):
    """One slot at a time with both LEDs, back and forth: 0, 1, 2, 3, 2, 1, ... 0"""
    steps = []
    for step in range(sweeps * 2 * (SLOTS - 1) + 1):
        pos = step % (2 * (SLOTS - 1))
        slot = pos if pos < SLOTS else 2 * (SLOTS - 1) - pos
        lit = [i == slot for i in range(SLOTS)]
        steps.append((step_ms, lit, lit))
    return steps


save("identify", sweep(120, 3) + [(1000, NONE, NONE)])
save("wifi-clear", [(1000, NONE, first(1)), (1000, NONE, first(2)), (1000, NONE, first(3)),
                    (1500, NONE, first(4)), (1000, NONE, NONE)])

# Patterns for one slot (led_state_t)
save("slot-synced", slot_pattern("------------", "____________"), slots=1)
save("slot-updating", slot_pattern("-----_______", "____________"), slots=1)
save("slot-unformatted", slot_pattern("--__--______", "____________"), slots=1)
save("slot-ams-error", slot_pattern("--__--__--__", "--__--__--__"), slots=1)
save("slot-reader-error", slot_pattern("____________", "--__--__--__"), slots=1)
save("slot-reader-disabled", slot_pattern("____________", "------______"), slots=1)
