@echo off
rem Measures how well Zoey hears you. Double-click this file.
cd /d "%~dp0"
title Zoey voice check
".venv\Scripts\python.exe" -m app.voice_check
pause
