@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto fallback
py -3.12 landmark_check_gui.py
if not errorlevel 1 exit /b 0
:fallback
python landmark_check_gui.py
if errorlevel 1 pause
