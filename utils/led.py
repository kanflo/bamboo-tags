#!/usr/bin/env python

"""

    # GET /ledstate/<slot index>/<state> (slot index: 1..4, state "ok", "off", "amsupdating", "amserror", "criticalerror", "flashalternate")
        "ok":
        "off":
        "amsupdating":
        "amserror":
        "flashalternate":
        "criticalerror":


./led.py 192.0.2.146 1 amsupdating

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
        led_state: str = sys.argv[3]
        try:
            r = requests.get(f"http://{host}:31313/ledstate/{index}/{led_state}", timeout=20)
        except requests.exceptions.ConnectionError:
            print("Error: failed to connect")
        else:
            if r.status_code == 200:
                print("Success")
            else:
                print(f"Error {r.status_code}: {r.reason}")


if __name__ == "__main__":
    main()
