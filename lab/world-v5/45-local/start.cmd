@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
py -3 -X utf8 -B author.py %*
if errorlevel 1 echo Check the message above. Python 3.11+ with Tk is required.
pause
