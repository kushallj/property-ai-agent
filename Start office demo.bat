@echo off
title Office demo
cd /d "%~dp0backend"
".venv\Scripts\python.exe" -X utf8 demo_office.py
pause
