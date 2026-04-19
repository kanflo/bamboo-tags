#!/bin/fish
python -m venv venv && source venv/bin/activate.fish && pip install -r requirements.txt
python3.11 -m venv venv311 && source venv311/bin/activate.fish && pip install -r requirements.txt
