#!/bin/bash
. venv/bin/activate
clear
echo -en "\033]0;Snitch\a"
python app_snitch.py --full-log
