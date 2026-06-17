#!/bin/bash
. venv/bin/activate
clear
echo -en "\033]0;Backend\a"
python app_backend.py --test data/filaments.sql "$@"
