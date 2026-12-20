@echo off
title Epilepsy Guard
cd /d "%~dp0"
:start
".venv\Scripts\python.exe" -u epilepsy_guard.py
echo Bot stopped. Restarting in 30 seconds. Close this window to stop it.
timeout /t 30 /nobreak >nul
goto start
