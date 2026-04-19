#!/bin/bash
ps -A -o 'pid,cmd' | sed 's/^[[:space:]]*//;s/[[:space:]]*$$//' | grep app\.py | grep -v grep | cut -d\  -f1 | xargs -r kill -9

