#!/bin/bash
. venv/bin/activate
clear
echo -en "\033]0;CLI\a"
python app_cli.py --full-log
