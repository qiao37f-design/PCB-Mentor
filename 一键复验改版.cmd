@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
py -3 -B -X utf8 scripts\replay_change.py --receipts
set "PM_CODE=%ERRORLEVEL%"
popd
if not "%PM_CODE%"=="0" echo Check that Python 3.12+ is installed. Review the error above.
if /I not "%~1"=="--no-pause" pause
exit /b %PM_CODE%
