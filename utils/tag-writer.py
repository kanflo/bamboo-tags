#!/usr/bin/env python

"""

./tag-writer.py 192.0.2.146 1 "v1/Bart Simpson/0001/Polyterra/GFL99/Rosy Red/ff0000ff/190/240/50"
./tag-writer.py 192.0.2.146 2 "v1/Bart Simpson/0002/Polyterra/GFL99/Yellow Mellow/ffff00ff/190/240/50"
./tag-writer.py 192.0.2.146 3 "v1/Bart Simpson/0003/Polyterra/GFL99/Orange Morange/ff8c00ff/190/240/50"
./tag-writer.py 192.0.2.146 4 "v1/Bart Simpson/0004/Polyterra/GFL99/Space Black/000000ff/190/240/50"

See pybamby/const.py FILAMENT_NAMES for other filemant types. We have the following common types:

    GFB99  Generic ABS
    GFG99  Generic PETG
    GFL99  Generic PLA
    GFL95  Generic PLA-High Speed
    GFL96  Generic PLA Silk
    GFU99  Generic TPU
    GFG60  PolyLite PETG
    GFL00  PolyLite PLA
    GFL01  PolyTerra PLA

Among the other filament types we find "Prima Value PLA Basic" with the type code "P456ff1d"

Color wheel here: https://www.rapidtables.com/web/color/color-wheel.html

"""

import sys
import requests
import urllib.parse

def main():
    if len(sys.argv) != 4:
        print(f"Usage: {sys.argv[0]} <shelf host> <index> <tag>")
        sys.exit(1)
    else:
        host: str = sys.argv[1]
        index = int(sys.argv[2])
        tag_data: str = sys.argv[3]
        tag_data = urllib.parse.quote_plus(tag_data).replace("+", "%20")
        try:
            r = requests.get(f"http://{host}:31313/writetag/{index}/{tag_data}", timeout=20)
        except requests.exceptions.ConnectionError:
            print("Error: failed to connect")
        else:
            if r.status_code == 200:
                print("Success")
            else:
                print(f"Error {r.status_code}: {r.reason}")


if __name__ == "__main__":
    main()
