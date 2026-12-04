#!/usr/bin/env python3
"""Draws the "Bamboo Tags" logo as an SVG, the letters built from bamboo sticks.

Each stroke of a letter is a straight stick, split into culm sections with a node between them.
White on transparent, for the green header of the web app. A vector logo stays sharp at any size,
unlike a scaled down bitmap.

    python3 make_logo.py ../../shelfbackend/webapp/static/logo.svg
    python3 make_logo.py logo-white.svg               # For the README on a dark theme
    python3 make_logo.py logo-green.svg "#3a7d44"     # For the README on a light theme
"""

import math
import sys

CAP = 60             # Letter height
STICK = 9.5          # Stick thickness
SECTION = 30         # Target length of a culm section, between two nodes
NODE_WIDTH = 1.3     # A node is this much wider than the stick
NODE_LENGTH = 3.2    # and this long
LETTER_GAP = 19      # Space between letters
WORD_GAP = 40        # Space between words
OVERHANG = 3         # How far sticks stick out past the corners they meet at

# The sticks of each letter as (x1, y1, x2, y2), y down, the letter is CAP high
LETTERS: dict[str, tuple[float, list[tuple[float, float, float, float]]]] = {
    "B": (36, [(0, 0, 0, 60), (0, 0, 27, 0), (0, 29, 29, 29), (0, 60, 31, 60),
               (31, 3, 31, 26), (35, 32, 35, 57)]),
    "A": (44, [(0, 60, 22, 0), (22, 0, 44, 60), (9, 38, 35, 38)]),
    "M": (46, [(0, 60, 0, 0), (0, 0, 23, 36), (23, 36, 46, 0), (46, 0, 46, 60)]),
    "O": (38, [(0, 0, 0, 60), (38, 0, 38, 60), (0, 0, 38, 0), (0, 60, 38, 60)]),
    "T": (42, [(0, 0, 42, 0), (21, 0, 21, 60)]),
    "G": (38, [(38, 0, 0, 0), (0, 0, 0, 60), (0, 60, 38, 60), (38, 60, 38, 32), (38, 32, 20, 32)]),
    "S": (38, [(38, 0, 0, 0), (0, 0, 0, 30), (0, 30, 38, 30), (38, 30, 38, 60), (38, 60, 0, 60)]),
}


def stick(x1: float, y1: float, x2: float, y2: float) -> tuple[list[str], list[str]]:
    """SVG elements of one stick: a culm with rounded ends and raised nodes between the sections.
    Returns the culm and its nodes apart, the nodes are drawn on top of all culms."""
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    # Stick out a bit past the ends, like lashed sticks
    x1, y1 = x1 - ux * OVERHANG, y1 - uy * OVERHANG
    x2, y2 = x2 + ux * OVERHANG, y2 + uy * OVERHANG
    length += 2 * OVERHANG
    culm = [f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" class="culm"/>']
    # A shade along one side gives the stick some roundness
    nx, ny = -uy * STICK * 0.24, ux * STICK * 0.24
    culm.append(f'<line x1="{x1 + nx:.2f}" y1="{y1 + ny:.2f}" x2="{x2 + nx:.2f}" y2="{y2 + ny:.2f}" class="shade"/>')
    nodes: list[str] = []
    sections = max(1, round(length / SECTION))
    angle = math.degrees(math.atan2(uy, ux))
    for i in range(1, sections):
        cx, cy = x1 + ux * length * i / sections, y1 + uy * length * i / sections
        # A ring a bit wider than the stick, with a line across
        nodes.append(f'<rect x="{-NODE_LENGTH / 2:.2f}" y="{-STICK * NODE_WIDTH / 2:.2f}" width="{NODE_LENGTH:.2f}" '
                     f'height="{STICK * NODE_WIDTH:.2f}" rx="{NODE_LENGTH / 2:.2f}" class="node" '
                     f'transform="translate({cx:.2f} {cy:.2f}) rotate({angle:.1f})"/>')
        nodes.append(f'<line x1="0" y1="{-STICK * NODE_WIDTH / 2 + 0.6:.2f}" x2="0" y2="{STICK * NODE_WIDTH / 2 - 0.6:.2f}" '
                     f'class="ring" transform="translate({cx:.2f} {cy:.2f}) rotate({angle:.1f})"/>')
    return culm, nodes


def leaf(x: float, y: float, angle: float, size: float) -> str:
    """A bamboo leaf with its base at (x, y)"""
    return (f'<path transform="translate({x:.2f} {y:.2f}) rotate({angle:.1f}) scale({size / 20:.3f})" '
            f'd="M0 0 C6 -5 14 -4 20 0 C14 4 6 5 0 0 Z" class="leaf"/>')


def logo(text: str = "BAMBOO TAGS", color: str = "#ffffff") -> str:
    """The logo in color, white for the green header of the web app"""
    elements: list[str] = []
    all_nodes: list[str] = []
    x = STICK + OVERHANG
    leaf_at: tuple[float, float]|None = None
    for char in text:
        if char == " ":
            x += WORD_GAP - LETTER_GAP
            continue
        width, sticks = LETTERS[char]
        for x1, y1, x2, y2 in sticks:
            culm, nodes = stick(x + x1, STICK + y1, x + x2, STICK + y2)
            elements += culm
            all_nodes += nodes
        if char == "T" and leaf_at is None:
            # Leaves sprouting from the top of the T
            leaf_at = (x + width - 4, STICK)
        x += width + LETTER_GAP
    elements += all_nodes
    if leaf_at is not None:
        lx, ly = leaf_at
        elements.append(leaf(lx, ly, -35, 30))
        elements.append(leaf(lx, ly, 0, 22))
    width = x - LETTER_GAP + STICK + OVERHANG + 14
    height = CAP + 2 * STICK
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {-6:.0f} {width:.0f} {height + 6:.0f}" width="{width:.0f}" height="{height + 6:.0f}">
<title>Bamboo Tags</title>
<style>
.culm {{ stroke: {color}; stroke-width: {STICK}; stroke-linecap: round; }}
.shade {{ stroke: #000000; stroke-opacity: 0.10; stroke-width: {STICK * 0.3:.2f}; stroke-linecap: round; }}
.node {{ fill: {color}; }}
.ring {{ stroke: #000000; stroke-opacity: 0.25; stroke-width: 0.8; }}
.leaf {{ fill: {color}; }}
</style>
{chr(10).join(elements)}
</svg>
'''


if __name__ == "__main__":
    # make_logo.py [output file] [color]
    svg = logo(color=sys.argv[2]) if len(sys.argv) > 2 else logo()
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w") as f:
            f.write(svg)
    else:
        print(svg)
