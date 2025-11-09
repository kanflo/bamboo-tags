#!/bin/bash
clear
. venv311/bin/activate
echo -en "\033]0;Printer\a"
python app_printer.py --test
