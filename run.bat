@echo off
setlocal
cd /d "%~dp0"
title AgriConnect - Setup and Server

REM Find a working Python installation (Python 3.10 or newer).
where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo ERROR: Python was not found.
        echo Install Python 3.10 or newer from https://www.python.org/downloads/
        echo During installation, select "Add Python to PATH".
        pause
        exit /b 1
    )
    set "PY=python"
)

if not exist venv\Scripts\python.exe (
    echo [1/4] Creating virtual environment...
    %PY% -m venv venv
    if errorlevel 1 goto :error
)

set "VPY=%CD%\venv\Scripts\python.exe"
echo [2/4] Updating pip...
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto :error

echo [3/4] Installing project dependencies...
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto :error

if not exist .env copy .env.example .env >nul

echo [4/4] Starting AgriConnect...
echo.
echo Open this address in your browser: http://127.0.0.1:5000
echo Keep this window open while using the website.
echo Press Ctrl+C to stop the server.
echo.
"%VPY%" app.py
if errorlevel 1 goto :error
pause
exit /b 0

:error
echo.
echo SETUP FAILED. Read the error message above.
echo Common causes: unsupported Python version, no internet during package installation,
echo or antivirus blocking the virtual environment.
echo Recommended: install Python 3.12 (64-bit), then run this file again.
pause
exit /b 1
