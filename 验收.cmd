@echo off
py -3 -X utf8 "%~dp0scripts\accept.py" --open
if errorlevel 1 (
  pause
  exit /b 2
)
exit /b 0
