#!/bin/bash
# Opens the JobHunt OS dashboard (http://127.0.0.1:8765) on macOS. Double-click it in Finder.
# Starts the server in the background first if it is not running; otherwise it just opens the page.
cd "$(dirname "$0")" || exit 1
nohup python3 os/server.py >/dev/null 2>&1 &
