@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ========================================================
echo       Python Toolbox - GUI Launcher
echo ========================================================
echo.

REM --- 0. Update the current branch ---
REM cmd reads this file while running it, and the pull may change it. Keeping the
REM pull and restart in one block means the block is read before the pull happens.
if not "%~1"=="--no-update" (
    where git >nul 2>nul
    if !errorlevel! equ 0 (
        echo [UPDATE] Pulling the latest changes for the current branch...
        set "GIT_TERMINAL_PROMPT=0"
        git pull --ff-only
        if !errorlevel! neq 0 echo [WARNING] Update failed. Launching the local version.
        set "GIT_TERMINAL_PROMPT="
    ) else (
        echo [WARNING] Git not found. Skipping update.
    )
    call "%~f0" --no-update
    exit /b !errorlevel!
)

REM --- 1. Detect UV ---
where uv >nul 2>nul
if %errorlevel% equ 0 (
    echo [INFO] Detected uv. Using uv for execution...
    uv run main.py
    set "EXIT_CODE=!errorlevel!"
    if !EXIT_CODE! neq 0 (
        echo [ERROR] uv execution failed.
        pause
    )
    exit /b !EXIT_CODE!
)

REM --- 2. Detect Python Executable (Fallback) ---
set PYTHON_CMD=
where python >nul 2>nul
if %errorlevel% equ 0 set PYTHON_CMD=python

if "%PYTHON_CMD%"=="" (
    where python3 >nul 2>nul
    if !errorlevel! equ 0 set PYTHON_CMD=python3
)

if "%PYTHON_CMD%"=="" (
    where py >nul 2>nul
    if !errorlevel! equ 0 set PYTHON_CMD=py
)

if "%PYTHON_CMD%"=="" (
    echo [ERROR] Python not found. Please install Python or uv.
    pause
    exit /b 1
)

echo [INFO] Using Python: %PYTHON_CMD%

REM --- 3. Check/Create Virtual Environment ---
if not exist "venv" (
    echo [SETUP] Creating virtual environment...
    "%PYTHON_CMD%" -m venv venv
    if !errorlevel! neq 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [INFO] Using existing virtual environment.
)

REM --- 4. Activate Virtual Environment ---
echo [SETUP] Activating virtual environment...
if exist "venv\Scripts\activate.bat" goto ActivateVenv

echo [ERROR] Virtual environment seems broken (activate.bat not found).
echo [INFO] Deleting venv and trying again...
rmdir /s /q venv
"%PYTHON_CMD%" -m venv venv

if exist "venv\Scripts\activate.bat" goto ActivateVenv

echo [FATAL] Failed to recreate virtual environment.
pause
exit /b 1

:ActivateVenv
call venv\Scripts\activate.bat

REM --- 5. Install Dependencies ---
echo [SETUP] Installing dependencies from requirements.txt...
pip install -q -r requirements.txt
if !errorlevel! neq 0 (
    echo [WARNING] Failed to install some dependencies. Application may not work correctly.
)

REM --- 6. Launch Application ---
echo [LAUNCH] Starting Python Toolbox GUI...
python main.py

if !errorlevel! neq 0 (
    echo [ERROR] Application crashed.
    pause
)

