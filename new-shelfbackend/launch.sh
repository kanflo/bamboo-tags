#!/bin/fish
clear
ps -A -o 'pid,cmd' | sed 's/^[[:space:]]*//;s/[[:space:]]*$$//' | grep app_backend\.py | grep -v grep | cut -d\  -f1 | xargs -r kill -9
# . venv/bin/activate.fish ; python app.py
python app_backend.py --test
