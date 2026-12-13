@echo off
setlocal enabledelayedexpansion

echo ========================================================
echo       Python Toolbox - Automated Test Runner
echo ========================================================

REM Ensure we are in the project root
cd /d "%~dp0"

REM --- 1. Detect UV ---
where uv >nul 2>nul
if %errorlevel% equ 0 (
    echo [INFO] Detected uv. Using uv for testing...
    uv run run_tests.py --test
    set TEST_EXIT_CODE=!errorlevel!
    goto PostTest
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
)

REM --- 4. Activate Virtual Environment ---
echo [SETUP] Activating virtual environment...
if exist "venv\Scripts\activate.bat" goto ActivateVenv

echo [ERROR] Virtual environment seems broken (activate.bat not found).
echo [INFO] Deleting venv and trying again...
rmdir /s /q venv
"%PYTHON_CMD%" -m venv venv

:ActivateVenv
call venv\Scripts\activate.bat

REM --- 5. Install Dependencies ---
echo [SETUP] Checking core dependencies...
pip install -r requirements.txt >nul 2>&1

echo [SETUP] Checking test dependencies...
pip install -r requirements-test.txt >nul 2>&1
if !errorlevel! neq 0 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

REM --- 6. Run Tests ---
echo.
echo [EXEC] Running Test Suite...
echo --------------------------------------------------------
python run_tests.py --test

REM Capture exit code
set TEST_EXIT_CODE=!errorlevel!

:PostTest
echo --------------------------------------------------------
if %TEST_EXIT_CODE% equ 0 (
    echo [SUCCESS] All tests passed!
) else (
    echo [FAILURE] Some tests failed. Check output above.
)

echo [INFO] HTML Report available at: tests\report.html

echo.
pause

