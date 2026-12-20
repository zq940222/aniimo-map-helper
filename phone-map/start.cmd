@echo off
cd /d "%~dp0"
if exist "..\runtime\python.exe" (
  "..\runtime\python.exe" -X utf8 bridge.py --lan
) else (
  python -X utf8 bridge.py --lan
)
if errorlevel 1 pause
