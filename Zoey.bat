@echo off
rem Starts Zoey. Double-click this file.
cd /d "%~dp0"
title Zoey is running
".venv\Scripts\python.exe" -m zoey %*
if errorlevel 1 pause
