@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"
set "PYTHONDONTWRITEBYTECODE=1"
if defined CREATIVE_STUDIO_PYTHON goto selected
where py.exe >nul 2>nul
if errorlevel 1 goto python
py -3 "%~dp0launch_windows.py" %*
goto result
:selected
"%CREATIVE_STUDIO_PYTHON%" "%~dp0launch_windows.py" %*
goto result
:python
where python.exe >nul 2>nul
if errorlevel 1 goto missing
python "%~dp0launch_windows.py" %*
goto result
:missing
echo Python 3.10+ is required. See BAT-DAU.txt.
set "RESULT=1"
goto finish
:result
set "RESULT=%ERRORLEVEL%"
:finish
if not "%RESULT%"=="0" if "%~1"=="" pause
exit /b %RESULT%

