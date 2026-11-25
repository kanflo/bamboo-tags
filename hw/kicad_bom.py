#!/usr/bin/env python3
"""Write a grouped BOM in Markdown from a KiCad schematic (.kicad_sch), without KiCad.

Lists the placed symbols that are in the BOM and not DNP, power symbols left out, grouped by
value, footprint and datasheet. Hierarchical sheets are not followed.

    python3 hw/kicad_bom.py hw/filament-shelf/filament-shelf.kicad_sch > hw/filament-shelf/bom.md
"""
import os
import re
import sys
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


def main():
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} <file.kicad_sch>")
    path = sys.argv[1]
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

    rows = sorted(groups.items(), key=lambda item: ref_key(min(item[1], key=ref_key)))
    print(f"# BOM of {os.path.basename(path).removesuffix('.kicad_sch')}")
    print()
    print(f"Generated from `{os.path.basename(path)}` by `hw/kicad_bom.py`, do not edit by hand.")
    print()
    print("| Qty | References | Value | Footprint | Datasheet |")
    print("| ---: | --- | --- | --- | --- |")
    for (value, footprint, datasheet), refs in rows:
        refs = sorted(refs, key=ref_key)
        link = f"[link]({datasheet})" if datasheet else ""
        print(f"| {len(refs)} | {', '.join(refs)} | {value} | {footprint} | {link} |")
    print()
    print(f"{sum(len(r) for r in groups.values())} parts in {len(groups)} lines.")


if __name__ == "__main__":
    main()
