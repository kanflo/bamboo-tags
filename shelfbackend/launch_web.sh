#!/bin/bash
. venv/bin/activate
clear
echo -en "\033]0;web app\a"
python app_web.py
