@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Shows which models an API key can use. Provider names are in providers.toml (e.g. agentrouter, crowllm).
set /p PROVIDER=Provider name from providers.toml (for example agentrouter): 
set /p KEY=API key: 
set AGENTROUTER_API_KEY=%KEY%
set CROWLLM_API_KEY=%KEY%
set NUMES_API_KEY=%KEY%
set COARENA_API_KEY=%KEY%
set GROQ_API_KEY=%KEY%
set ONEAIAPIKEY_API_KEY=%KEY%
aiworld.exe models --provider %PROVIDER%
pause
