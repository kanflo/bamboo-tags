#!/usr/bin/env python3
"""Write a grouped BOM in Markdown from a KiCad schematic (.kicad_sch), without KiCad.

Lists the placed symbols that are in the BOM and not DNP, power symbols left out, grouped by
value, footprint and datasheet. Hierarchical sheets are not followed.

With --parts, the order data in a CSV file (value, footprint, tme, mpn, url, note) is
added to the lines with the same value and footprint. Rows that match no line, such as the power
supply, are listed under "Other parts". Boards that go on this one, given with --board, get a
section each.

    python3 hw/kicad_bom.py hw/filament-shelf/filament-shelf.kicad_sch --parts hw/filament-shelf/tme-parts.csv \
        --board hw/filament-shelf-yd-esp32-s3/filament-shelf-yd-esp32-s3.kicad_sch > hw/filament-shelf/bom.md

hw/filament-shelf/Makefile has the command used for the shelf.
"""
import argparse
import csv
import os
import re
from collections import defaultdict
from typing import Any


def parse(text: str) -> list[Any]:
    """Parse an S-expression into nested lists of strings"""
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|\(|\)|[^\s()"]+', text)
    stack: list[list[Any]] = [[]]
    for token in tokens:
        if token == "(":
            stack.append([])
        elif token == ")":
            node = stack.pop()
            stack[-1].append(node)
        elif token.startswith('"'):
            stack[-1].append(token[1:-1].replace('\\"', '"'))
        else:
            stack[-1].append(token)
    return stack[0][0]


def children(node: list[Any], name: str) -> list[list[Any]]:
    return [c for c in node if isinstance(c, list) and len(c) > 0 and c[0] == name]


def flag(node: list[Any], name: str, default: str) -> str:
    found = children(node, name)
    return found[0][1] if found else default


def ref_key(ref: str) -> tuple[str, int]:
    """Sort R2 before R10"""
    match = re.match(r"([A-Za-z]+)(\d+)", ref)
    return (match.group(1), int(match.group(2))) if match else (ref, 0)


def tme_cell(part: dict[str, str]) -> str:
    if not part.get("tme"):
        return ""
    return f"[{part['tme']}]({part['url']})" if part.get("url") else part["tme"]


def board_rows(path: str) -> dict[tuple[str, str, str], list[str]]:
    """The references of the parts on the board, by value, footprint and datasheet"""
    with open(path, "r") as f:
        root = parse(f.read())
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for symbol in children(root, "symbol"):
        lib_id = children(symbol, "lib_id")[0][1]
        if lib_id.startswith("power:") or flag(symbol, "in_bom", "yes") != "yes" or flag(symbol, "dnp", "no") == "yes":
            continue
        props = {p[1]: p[2] for p in children(symbol, "property")}
        ref = props.get("Reference", "?")
        if ref.startswith("#"):
            continue
        footprint = props.get("Footprint", "").split(":")[-1]
        datasheet = props.get("Datasheet", "")
        if datasheet == "~":
            datasheet = ""
        groups[(props.get("Value", ""), footprint, datasheet)].append(ref)
    return groups


def print_board(groups: dict[tuple[str, str, str], list[str]], parts: dict[tuple[str, str], dict[str, str]],
                used: set[tuple[str, str]]):
    """The table of one board, adds the order data it used to used"""
    rows = sorted(groups.items(), key=lambda item: ref_key(min(item[1], key=ref_key)))
    if parts:
        print("| Qty | References | Value | Footprint | TME | Manufacturer part | Note |")
        print("| ---: | --- | --- | --- | --- | --- | --- |")
    else:
        print("| Qty | References | Value | Footprint | Datasheet |")
        print("| ---: | --- | --- | --- | --- |")
    lines = 0
    if parts:
        # One line per part to order: lines with the same footprint and TME part are merged,
        # eg. connectors with a value per connector
        merged: dict[tuple[str, ...], dict[str, Any]] = {}
        for (value, footprint, datasheet), refs in rows:
            part = parts.get((value, footprint), {})
            used.add((value, footprint))
            key = (footprint, part["tme"]) if part.get("tme") else (value, footprint, datasheet)
            line = merged.setdefault(key, {"values": [], "refs": [], "footprint": footprint, "part": part})
            shown_value = f"[{value}]({datasheet})" if datasheet else value
            if shown_value not in line["values"]:
                line["values"].append(shown_value)
            line["refs"] += refs
        for line in sorted(merged.values(), key=lambda line: ref_key(min(line["refs"], key=ref_key))):
            refs = sorted(line["refs"], key=ref_key)
            part = line["part"]
            print(f"| {len(refs)} | {', '.join(refs)} | {', '.join(line['values'])} | {line['footprint']} | {tme_cell(part)} "
                  f"| {part.get('mpn', '')} | {part.get('note', '')} |")
        lines = len(merged)
    else:
        for (value, footprint, datasheet), refs in rows:
            refs = sorted(refs, key=ref_key)
            link = f"[link]({datasheet})" if datasheet else ""
            print(f"| {len(refs)} | {', '.join(refs)} | {value} | {footprint} | {link} |")
        lines = len(rows)
    print()
    print(f"{sum(len(r) for r in groups.values())} parts in {lines} lines.")


def name(path: str) -> str:
    return os.path.basename(path).removesuffix(".kicad_sch")


def main():
    parser = argparse.ArgumentParser(description="Write a grouped BOM in Markdown from a KiCad schematic")
    parser.add_argument("schematic", help="The .kicad_sch file")
    parser.add_argument("--board", action="append", default=[], metavar="SCHEMATIC",
                        help="The .kicad_sch file of a board that goes on this one, listed in a section of its own")
    parser.add_argument("--parts", help="CSV file with the order data of the parts")
    parser.add_argument("--order-note", help="Text shown above the table, eg. where the order data comes from")
    args = parser.parse_args()
    path: str = args.schematic
    parts: dict[tuple[str, str], dict[str, str]] = {}
    if args.parts:
        with open(args.parts, "r", newline="") as f:
            for row in csv.DictReader(f):
                parts[(row["value"], row["footprint"])] = row

    used: set[tuple[str, str]] = set()
    print(f"# BOM of {name(path)}")
    print()
    schematics = [path, *args.board]
    sources = ", ".join(f"`{os.path.basename(s)}`" for s in schematics) + (f" and `{os.path.basename(args.parts)}`" if args.parts else "")
    print(f"Generated from {sources} by `hw/kicad_bom.py`, do not edit by hand.")
    print()
    if args.order_note:
        print(args.order_note)
        print()
    print_board(board_rows(path), parts, used)
    for board in args.board:
        print()
        print(f"## {name(board)}")
        print()
        print_board(board_rows(board), parts, used)

    other = [part for key, part in parts.items() if key not in used]
    if other:
        print()
        print("## Other parts")
        print()
        print("| Part | TME | Manufacturer part | Note |")
        print("| --- | --- | --- | --- |")
        for part in other:
            print(f"| {part['value']} | {tme_cell(part)} | {part.get('mpn', '')} | {part.get('note', '')} |")

if __name__ == "__main__":
    main()
