@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem A strong model writes each resident's full character: looks, mind, history, secrets, goals.
rem One person takes about a minute; it can be stopped and continued. Keys live only in this window.
if not exist worlds mkdir worlds
if not exist worlds\kyiv.db (
  echo Creating a new world of 40 Kyiv residents, 1 January 2019...
  aiworld.exe new --db worlds\kyiv.db --seed 2019 --residents 40
)
set /p GROQ_API_KEY=Groq API key (or Enter to skip): 
set /p COARENA_API_KEY=Coarena API key (or Enter to skip): 
set MIND=
if not "%GROQ_API_KEY%"=="" set MIND=groq-gpt-oss-120b
if "%MIND%"=="" if not "%COARENA_API_KEY%"=="" set MIND=coarena-gpt-6-luna
if "%MIND%"=="" (
  echo No key entered.
  pause
  exit /b 1
)
echo Writing characters with %MIND% ... (close the window to stop; run again to continue)
aiworld.exe cast --db worlds\kyiv.db --mind %MIND% --brief exceptional
pause
