@echo off
REM Run MapsMonitoring Pro from source on Windows (needs Python 3.10+ from python.org).
REM First run creates a private environment in .venv - nothing is installed system-wide.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creating environment, first run only...
  py -3 -m venv .venv || python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
  .venv\Scripts\python -m pip install -e .
)
start "" .venv\Scripts\pythonw.exe -m mapsmon gui
