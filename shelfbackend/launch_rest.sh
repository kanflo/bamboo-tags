#!/bin/bash
. venv/bin/activate
clear
echo -en "\033]0;REST API\a"
python app_rest.py
