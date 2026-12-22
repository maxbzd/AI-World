@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Starts AI World with the built-in stand-in minds (no keys needed) and opens the city.
if not exist worlds mkdir worlds
if not exist worlds\kyiv.db (
  echo Creating a new world of 80 Kyiv residents, 1 January 2019 (portraits are written by rules)...
  aiworld.exe new --db worlds\kyiv.db --seed 2019 --residents 80
  aiworld.exe cast --db worlds\kyiv.db --mind mock --brief exceptional
)
set AIWORLD_MIND=mock
start "" http://127.0.0.1:8787/
echo Server running at http://127.0.0.1:8787/  (close this window to stop it)
aiworld-server.exe --db worlds\kyiv.db
pause
