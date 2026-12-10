@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Starts AI World where real language models think for the residents.
rem Keys are typed here and live only in this window. Press Enter to skip a provider.
if not exist worlds mkdir worlds
if not exist worlds\kyiv.db (
  echo Creating a new world of 20 Kyiv residents, 1 January 2019...
  aiworld.exe new --db worlds\kyiv.db --seed 2019 --residents 20
)
set /p GROQ_API_KEY=Groq API key (or Enter to skip): 
set /p COARENA_API_KEY=Coarena API key (or Enter to skip): 
set MIND=
if not "%GROQ_API_KEY%"=="" if not "%COARENA_API_KEY%"=="" set MIND=mix:groq-gpt-oss-120b,coarena-gpt-6-luna,groq-gpt-oss-20b,coarena-gemini-3-8-flash
if "%MIND%"=="" if not "%GROQ_API_KEY%"=="" set MIND=mix:groq-gpt-oss-120b,groq-gpt-oss-20b,groq-qwen3.8-27b
if "%MIND%"=="" if not "%COARENA_API_KEY%"=="" set MIND=mix:coarena-gpt-6-luna,coarena-gemini-3-8-flash,coarena-ergo-1-0
if "%MIND%"=="" (
  echo No keys entered: using the stand-in minds.
  set MIND=mock
)
set AIWORLD_MIND=%MIND%
set AIWORLD_LLM_LOG=worlds\llm-log.jsonl
echo Minds: %AIWORLD_MIND%
echo Model answers are saved in worlds\kyiv.db, so a repeated run costs nothing.
start "" http://127.0.0.1:8787/real.html
aiworld-server.exe --db worlds\kyiv.db
pause
