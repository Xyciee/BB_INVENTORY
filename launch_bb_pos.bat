@echo off
title BABY BRIGHT POS Server
cd /d "%~dp0"

set "PY_EXE=C:\Users\IPO-IT2\AppData\Local\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"

rem Check if port 8000 is already running
netstat -ano | findstr /R /C:":8000 .*LISTENING" >nul 2>&1
if %errorlevel%==0 (
    echo BABY BRIGHT POS is already running. Opening browser...
    start "" "http://127.0.0.1:8000/"
    exit /b 0
)

echo ==================================================
echo   BABY BRIGHT POS ^& INVENTORY SYSTEM
echo   Starting server at http://127.0.0.1:8000/
echo   Keep this window open while using the POS.
echo   Close this window to stop the server.
echo ==================================================
echo.

rem Open browser once server is ready
start "" /B cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:8000/"

"%PY_EXE%" manage.py runserver 127.0.0.1:8000 --noreload

if %errorlevel% neq 0 (
    echo.
    echo Server stopped with an error. Press any key to close...
    pause >nul
)
