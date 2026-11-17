#!/bin/bash
. venv/bin/activate
clear
echo -en "\033]0;Shelf Log\a"
python app_shelflog.py
