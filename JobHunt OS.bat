@echo off
rem Opens the JobHunt OS dashboard (http://127.0.0.1:8765). Starts the server first if it is not running.
cd /d "%~dp0"
start "" pythonw "%~dp0os\server.py"
