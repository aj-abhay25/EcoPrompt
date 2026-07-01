@echo off
cd /d "%~dp0"
if not defined PORT set PORT=8765
python server.py
