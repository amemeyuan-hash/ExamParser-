@echo off
cd /d "%~dp0"
start "" "venv_marker\Scripts\pythonw.exe" "src\db_exporter_gui.py"
