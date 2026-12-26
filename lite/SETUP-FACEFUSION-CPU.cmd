@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"
where py.exe >nul 2>nul
if errorlevel 1 goto python
py -3.12 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>nul
if errorlevel 1 goto python
py -3.12 "%~dp0setup_facefusion_cpu.py" %*
goto result
:python
where python.exe >nul 2>nul
if errorlevel 1 goto missing
python "%~dp0setup_facefusion_cpu.py" %*
goto result
:missing
echo Python 3.12 64-bit required: https://www.python.org/downloads/
set "RESULT=1"
goto finish
:result
set "RESULT=%ERRORLEVEL%"
:finish
pause
exit /b %RESULT%
