#!/bin/fish
rm -rf venv && python -m venv venv && source venv/bin/activate.fish && pip install -r requirements.txt
